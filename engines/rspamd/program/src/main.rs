//! Runs rspamd behind the Sandpost engine protocol (see protocol/README.md).
//!
//! rspamd is a server of several processes. This program starts it on a socket in a folder of its own and
//! translates requests. Between the two stands a guard, this same program, that ends rspamd when we are gone:
//! Sandpost may kill us without notice.
use serde_json::{Value, json};
use std::collections::BTreeSet;
use std::ffi::OsString;
use std::fs::{self, File};
use std::io::{self, BufRead, BufReader, Read, Write};
use std::os::unix::fs::symlink;
use std::os::unix::net::UnixStream;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio, exit};
use std::time::{Duration, Instant};

const PROTOCOL: u64 = 1;
const MAXIMUM_MESSAGE: u64 = 64 * 1024 * 1024;
const MAXIMUM_LINE: u64 = 64 * 1024;
const MAXIMUM_TEXT: usize = 1024;
const MAXIMUM_PROBLEMS: usize = 50;
const START_TIMEOUT: Duration = Duration::from_secs(25);
const STOP_TIMEOUT: Duration = Duration::from_millis(1200);
/// Actions of rspamd that do not call a message spam.
const HARMLESS_ACTIONS: [&str; 3] = ["no action", "greylist", "soft reject"];

type Failure = Box<dyn std::error::Error>;

/// What the command line asks for.
#[derive(Default)]
struct Options {
    state: PathBuf,
    rules: Vec<PathBuf>,
    without_default_rules: bool,
    validate: bool,
}

/// The files of one run, in a folder that nobody else uses and that disappears with it.
struct Run {
    package: PathBuf,
    directory: PathBuf,
    /// The user's files, each with the name that rspamd sees.
    links: Vec<(String, PathBuf)>,
    /// Rule files that rspamd would ignore.
    problems: Vec<String>,
}

fn main() {
    let arguments: Vec<OsString> = std::env::args_os().skip(1).collect();
    let result = if arguments.first().is_some_and(|argument| argument == "--guard") {
        guard(&arguments[1..])
    } else {
        parse(arguments).and_then(run)
    };
    if let Err(error) = result {
        eprintln!("{error}");
        exit(1);
    }
}

/// Read the command line described by the protocol.
fn parse(arguments: Vec<OsString>) -> Result<Options, Failure> {
    let mut options = Options::default();
    let mut arguments = arguments.into_iter();
    while let Some(argument) = arguments.next() {
        match argument.to_str() {
            Some("--state") => options.state = arguments.next().ok_or("--state needs a folder")?.into(),
            Some("--rules") => options.rules.push(arguments.next().ok_or("--rules needs a folder")?.into()),
            Some("--without-default-rules") => options.without_default_rules = true,
            Some("--validate") => options.validate = true,
            _ => return Err(format!("unknown argument {}", argument.to_string_lossy()).into()),
        }
    }
    if !options.state.is_dir() {
        return Err("--state must be a folder".into());
    }
    Ok(options)
}

/// Prepare the files of this run and do what was asked.
fn run(options: Options) -> Result<(), Failure> {
    let run = Run::create(&options, "")?;
    // Sockets are named from here, because their whole path may be too long.
    std::env::set_current_dir(&run.directory)?;
    let result = if options.validate { validate(&run, options) } else { serve(&run) };
    let _ = fs::remove_dir_all(&run.directory);
    result
}

impl Run {
    /// Write the configuration that joins the packaged rules and the user's.
    fn create(options: &Options, suffix: &str) -> Result<Self, Failure> {
        let package = std::env::current_exe()?.canonicalize()?.parent().and_then(Path::parent)
            .ok_or("the program is not in its package")?.to_owned();
        let runs = options.state.canonicalize()?.join("runs");
        fs::create_dir_all(&runs)?;
        remove_old_runs(&runs);
        let directory = runs.join(format!("{}{suffix}", std::process::id()));
        let _ = fs::remove_dir_all(&directory);
        for name in ["local.d", "lua.local.d", "maps", "rules"] {
            fs::create_dir_all(directory.join(name))?;
        }
        // With names of ours for everything, no path of the user is ever written in a configuration file.
        symlink(&package, directory.join("package"))?;

        let mut parts = vec![package.join("rspamd.conf")];
        if !options.without_default_rules {
            parts.push(package.join("default-rules.conf"));
        }
        let known = known_files(&package, &parts)?;
        let mut main = String::new();
        for part in &parts {
            let name = part.file_name().unwrap_or_default().to_string_lossy();
            main += &format!(".include \"$LOCAL_CONFDIR/package/{name}\"\n");
        }
        let mut problems = Vec::new();
        let mut included: Vec<(String, String)> = Vec::new();
        let mut links = Vec::new();
        for (level, rules) in options.rules.iter().enumerate() {
            for path in rule_files(rules) {
                let name = path.file_name().unwrap_or_default().to_string_lossy().into_owned();
                match path.extension().and_then(|extension| extension.to_str()) {
                    Some("conf") if known.contains(&name) => {
                        // The last folder has the highest priority.
                        let link = format!("rules/{level}-{name}");
                        symlink(&path, directory.join(&link))?;
                        let line = format!(".include(priority={},duplicate=merge) \"$LOCAL_CONFDIR/{link}\"\n", level + 2);
                        links.push((link, path));
                        match included.iter_mut().find(|(known, _)| *known == name) {
                            Some((_, lines)) => lines.push_str(&line),
                            None => included.push((name, line)),
                        }
                    }
                    Some("conf") => problems.push(format!("{}: rspamd reads no file with this name here", path.display())),
                    Some("lua") => {
                        // Run in the order of the folders, so the last one wins here too.
                        let link = format!("lua.local.d/{level}-{name}");
                        symlink(&path, directory.join(&link))?;
                        links.push((link, path));
                    }
                    Some("map") => {
                        let link = directory.join("maps").join(&name);
                        let _ = fs::remove_file(&link);
                        symlink(&path, link)?;
                    }
                    _ => {}
                }
            }
        }
        for (name, lines) in included {
            fs::write(directory.join("local.d").join(name), lines)?;
        }
        if options.without_default_rules {
            // The packaged Lua file, left out here, is what runs the user's.
            main += "lua = \"$LOCAL_CONFDIR/package/only-user-rules.lua\";\n";
        }
        fs::write(directory.join("rspamd.conf"), main)?;
        Ok(Self { package, directory, links, problems })
    }

    /// Return a program of rspamd that finds everything in the package and in this run, once we are in its folder.
    fn command(&self, program: &str) -> Command {
        // Absolute, because rspamd changes folder while it reads Lua files.
        let package = self.directory.join("package");
        let share = package.join("share");
        let program = package.join("bin").join(program);
        let libraries = package.join("lib");
        // On Linux the package brings its C library, whose loader has to start the programs.
        let loader = libraries.join("ld-linux.so");
        let mut command = if loader.is_file() {
            let mut command = Command::new(loader);
            command.arg("--library-path").arg(libraries).arg(program);
            command
        } else {
            Command::new(program)
        };
        for (name, path) in [
            ("CONFDIR", package.join("etc")),
            ("LOCAL_CONFDIR", self.directory.clone()),
            ("RUNDIR", self.directory.clone()),
            ("DBDIR", self.directory.clone()),
            ("LOGDIR", self.directory.clone()),
            ("SHAREDIR", share.clone()),
            ("RULESDIR", share.join("rules")),
            ("PLUGINSDIR", share.join("plugins")),
            ("LUALIBDIR", share.join("lualib")),
            ("WWWDIR", share.clone()),
        ] {
            let mut value = OsString::from(format!("--var={name}="));
            value.push(path);
            command.arg(value);
        }
        // Addresses of the lists that rspamd downloads become files that do not exist.
        command.env("RSPAMD_MAPS_MIRROR", self.directory.join("no-maps"))
            // GLib reads arguments in the encoding of the system, which here is unknown: accents would be refused.
            .env("CHARSET", "UTF-8")
            // Without the folders of the system, where another Lua could be installed.
            .env("LUA_PATH", share.join("lualib/?.lua")).env("LUA_CPATH", "");
        command
    }
}

/// Delete the folders of runs that were ended too abruptly to do it.
fn remove_old_runs(runs: &Path) {
    for entry in fs::read_dir(runs).into_iter().flatten().flatten() {
        let process = entry.file_name().to_string_lossy().trim_end_matches("-plain").parse::<i32>();
        // Signal 0 only asks whether the process exists.
        if process.is_ok_and(|process| unsafe { libc::kill(process, 0) } != 0) {
            let _ = fs::remove_dir_all(entry.path());
        }
    }
}

/// List the files directly in a folder of rules, in a stable order. A missing folder has none.
fn rule_files(directory: &Path) -> Vec<PathBuf> {
    let mut files: Vec<_> = fs::read_dir(directory).into_iter().flatten().flatten()
        .map(|entry| entry.path()).filter(|path| path.is_file()).collect();
    files.sort();
    files.into_iter().filter_map(|path| path.canonicalize().ok()).collect()
}

/// Return the names that the configuration in use looks for in `local.d`.
fn known_files(package: &Path, parts: &[PathBuf]) -> Result<BTreeSet<String>, Failure> {
    let mut texts = Vec::new();
    for part in parts {
        let text = fs::read_to_string(part)?;
        for name in quoted_after(&text, "\"$CONFDIR/") {
            texts.push(fs::read_to_string(package.join("etc").join(name))?);
        }
        texts.push(text);
    }
    Ok(texts.iter().flat_map(|text| quoted_after(text, "\"$LOCAL_CONFDIR/local.d/"))
        .filter(|name| name.ends_with(".conf")).map(str::to_owned).collect())
}

/// Return what follows a prefix up to the closing quote, wherever the prefix is.
fn quoted_after<'a>(text: &'a str, prefix: &str) -> Vec<&'a str> {
    text.split(prefix).skip(1).filter_map(|rest| rest.split('"').next()).collect()
}

/// Report every problem that rspamd finds in the rules.
fn validate(run: &Run, options: Options) -> Result<(), Failure> {
    // rspamd also complains of modules that we left out: what it says without the user's rules is not about them.
    let plain = Run::create(&Options { rules: Vec::new(), ..options }, "-plain")?;
    let expected = test_configuration(&plain)?.1;
    let _ = fs::remove_dir_all(&plain.directory);
    let (accepted, lines) = test_configuration(run)?;
    let mut problems = run.problems.clone();
    problems.extend(lines.iter().filter(|line| !expected.contains(line)).map(|line| {
        // Name the user's files as the user does.
        let line = run.links.iter().fold(line.clone(), |line, (link, path)| {
            line.replace(&*run.directory.join(link).to_string_lossy(), &path.to_string_lossy())
        });
        shorten(&line)
    }));
    problems.truncate(MAXIMUM_PROBLEMS);
    if !accepted && problems.is_empty() {
        problems.push("the rules are not valid".into());
    }
    respond(&json!({ "type": "validation", "valid": problems.is_empty(), "problems": problems }))
}

/// Return whether rspamd can work with a configuration, and everything it says about it.
fn test_configuration(run: &Run) -> Result<(bool, Vec<String>), Failure> {
    let output = run.command("rspamadm").args(["configtest", "--strict", "--config", "rspamd.conf"])
        .stdin(Stdio::null()).output()?;
    let text = [output.stdout, output.stderr].concat();
    let (mut accepted, mut lines) = (output.status.success(), Vec::new());
    for line in String::from_utf8_lossy(&text).lines().map(str::trim) {
        if line.ends_with(" errors found") {
            // It counts the lines above, and is printed only when nothing worse happened.
            accepted = true;
        } else if !line.is_empty() && !line.starts_with("syntax ") {
            lines.push(line.to_owned());
        }
    }
    Ok((accepted, lines))
}

/// Answer requests until standard input closes.
fn serve(run: &Run) -> Result<(), Failure> {
    let mut input = io::stdin().lock();
    let Some(hello) = read_request(&mut input)? else { return Ok(()) };
    if hello["type"] != "hello" || hello["protocol"] != PROTOCOL {
        return respond(&json!({ "type": "error", "message": "unsupported protocol" }));
    }
    let mut guard = start(run)?;
    let version = fs::read_to_string(run.package.join("version"))?;
    respond(&json!({ "type": "ready", "protocol": PROTOCOL, "engine": "rspamd", "version": version.trim() }))?;
    let result = answer_checks(&mut input);
    // Closing its input tells the guard to end rspamd.
    drop(guard.stdin.take());
    guard.wait()?;
    result
}

/// Start the guard, which starts rspamd, and wait until it accepts messages.
fn start(run: &Run) -> Result<Child, Failure> {
    let log = File::create("rspamd.log")?;
    let mut guard = Command::new(std::env::current_exe()?);
    let rspamd = run.command("rspamd");
    guard.arg("--guard").arg(rspamd.get_program()).args(rspamd.get_args())
        .args(["--no-fork", "--insecure", "--config", "rspamd.conf"]);
    for (name, value) in rspamd.get_envs() {
        guard.env(name, value.unwrap_or_default());
    }
    let mut guard = guard.stdin(Stdio::piped()).stdout(log.try_clone()?).stderr(log).spawn()?;
    let started = Instant::now();
    while request("GET /ping", &[]).is_err() {
        if guard.try_wait()?.is_some() || started.elapsed() > START_TIMEOUT {
            let log = fs::read("rspamd.log").unwrap_or_default();
            return Err(format!("rspamd did not start: {}", String::from_utf8_lossy(&log)).into());
        }
        std::thread::sleep(Duration::from_millis(20));
    }
    Ok(guard)
}

/// Start the given command and end it, with every process it started, when our input closes.
fn guard(command: &[OsString]) -> Result<(), Failure> {
    let (program, arguments) = command.split_first().ok_or("the guard needs a command")?;
    let mut child = Command::new(program).args(arguments).stdin(Stdio::null()).process_group(0).spawn()?;
    let group = -i32::try_from(child.id())?;
    let directory = std::env::current_dir()?;
    std::thread::spawn(move || {
        let _ = io::copy(&mut io::stdin().lock(), &mut io::sink());
        // Asked first, because rspamd removes its shared memory only when it ends by itself.
        unsafe { libc::kill(group, libc::SIGTERM) };
        std::thread::sleep(STOP_TIMEOUT);
        unsafe { libc::kill(group, libc::SIGKILL) };
    });
    let status = child.wait()?;
    unsafe { libc::kill(group, libc::SIGKILL) };
    // When our parent was killed nobody else does it; the parent does not mind if it is gone.
    if std::os::unix::process::parent_id() == 1 {
        let _ = fs::remove_dir_all(directory);
    }
    exit(i32::from(!status.success()))
}

/// Answer one check after the other.
fn answer_checks(input: &mut impl BufRead) -> Result<(), Failure> {
    while let Some(request) = read_request(input)? {
        // Without a usable length the next request cannot be found, so the engine stops.
        let length = request["length"].as_u64().filter(|length| *length <= MAXIMUM_MESSAGE);
        let (Some(length), true) = (length, request["type"] == "check") else {
            return Err("invalid request".into());
        };
        let mut message = vec![0; usize::try_from(length)?];
        input.read_exact(&mut message)?;
        let mut response = check(&message)
            .unwrap_or_else(|error| json!({ "type": "error", "message": shorten(&error.to_string()) }));
        response["id"] = request["id"].clone();
        respond(&response)?;
    }
    Ok(())
}

/// Check one message and translate the result.
fn check(message: &[u8]) -> Result<Value, Failure> {
    let result: Value = serde_json::from_slice(&request("POST /checkv2", message)?)?;
    let action = result["action"].as_str()
        .ok_or_else(|| result["error"].as_str().unwrap_or("rspamd gave no result").to_owned())?;
    let threshold = result["thresholds"].as_object().into_iter().flatten()
        .filter(|(name, _)| !HARMLESS_ACTIONS.contains(&name.as_str()))
        .filter_map(|(_, value)| value.as_f64()).reduce(f64::min);
    let mut findings: Vec<Value> = result["symbols"].as_object().into_iter().flatten()
        .map(|(name, symbol)| {
            let mut finding = json!({ "name": name, "score": symbol["score"] });
            if let Some(description) = symbol["description"].as_str() {
                finding["description"] = shorten(description).into();
            }
            finding
        }).collect();
    findings.sort_by(|first, second| first["name"].as_str().cmp(&second["name"].as_str()));
    let mut score = json!({ "value": result["score"] });
    if let Some(threshold) = threshold {
        score["threshold"] = threshold.into();
    }
    Ok(json!({
        "type": "result",
        "score": score,
        "engine_verdict": { "is_spam": !HARMLESS_ACTIONS.contains(&action), "label": action },
        "findings": findings,
    }))
}

/// Send one HTTP request to rspamd and return the body of its answer.
fn request(target: &str, body: &[u8]) -> Result<Vec<u8>, Failure> {
    let mut socket = UnixStream::connect("scan.sock")?;
    write!(socket, "{target} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nContent-Length: {}\r\n\r\n", body.len())?;
    socket.write_all(body)?;
    let mut answer = BufReader::new(socket);
    let mut length = None;
    loop {
        let mut line = String::new();
        if answer.read_line(&mut line)? == 0 {
            return Err("rspamd closed the connection".into());
        }
        if line.trim().is_empty() {
            break;
        }
        if let Some((name, value)) = line.split_once(':') && name.eq_ignore_ascii_case("content-length") {
            length = Some(value.trim().parse()?);
        }
    }
    let mut content = vec![0; length.ok_or("rspamd gave no length")?];
    answer.read_exact(&mut content)?;
    Ok(content)
}

/// Read one JSON line, or nothing when standard input is closed.
fn read_request(input: &mut impl BufRead) -> Result<Option<Value>, Failure> {
    let mut line = Vec::new();
    input.take(MAXIMUM_LINE).read_until(b'\n', &mut line)?;
    if line.is_empty() {
        return Ok(None);
    }
    if line.last() != Some(&b'\n') {
        return Err("the request is too long or incomplete".into());
    }
    Ok(Some(serde_json::from_slice(&line)?))
}

/// Keep a bounded part of a text.
fn shorten(text: &str) -> String {
    text.trim().chars().take(MAXIMUM_TEXT).collect()
}

/// Write one line of the protocol.
fn respond(response: &Value) -> Result<(), Failure> {
    let mut output = io::stdout().lock();
    writeln!(output, "{response}")?;
    Ok(output.flush()?)
}
