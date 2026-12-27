# Engine protocol, version 1

An engine is a program that Sandpost starts with the command in its `engine.json`. It reads requests from
standard input and writes responses to standard output. Standard error is only for diagnostics.

```text
<command> --state <directory> [--rules <directory>]... [--without-default-rules] [--validate]
```

- `--state` is a writable directory for the engine's own files.
- `--rules` holds the user's rule files. They are read after the engine's own rules. A missing directory
  means that there are none. Only files directly in the directory count, never those in its subdirectories.
- `--rules` is repeated for engines that declare `"layers": true` in `custom_rules`: first the rules for every
  version, then those for a series of versions, then those for this version. All of them count, and where two
  disagree the last one read wins. Other engines get only the first directory.
- `--without-default-rules` leaves out the engine's own rules, so only the user's count. Sandpost passes it
  only to engines that declare `"default_rules": { "optional": true }`.
- `--validate` checks the user's rules, writes one `validation` line and exits.

Every request and response is one line of UTF-8 JSON. Requests are answered in order, one at a time.
The engine exits when standard input closes.

## Start

```text
→ {"type":"hello","protocol":1}
← {"type":"ready","protocol":1,"engine":"spamassassin","version":"4.0.3"}
```

An engine that does not support the requested version answers with an `error` and exits.

## Check a message

The line is followed by exactly `length` bytes: the message as it was captured.

```text
→ {"type":"check","id":1,"length":18211}
→ <18211 bytes>
← {"type":"result","id":1,"score":{"value":4.7,"threshold":5},
   "engine_verdict":{"is_spam":false},
   "findings":[{"name":"MIME_HTML_ONLY","score":0.1,"description":"…"}]}
```

(The response is a single line; it is wrapped here to be readable.)

- `score` has `value` and optionally `threshold`, `minimum` and `maximum`. What the number means is in
  `engine.json`: its kind and whether spam is `higher` or `lower`. Engines are never compared.
- `engine_verdict` is the engine's own opinion.
- `findings` are the reasons, in any order. `score` and `description` are optional.
- At least one of `score` and `engine_verdict` is present.

A failed check answers `{"type":"error","id":1,"message":"…"}` and the engine stays available.

## Validate rules

```text
← {"type":"validation","valid":false,"problems":["config: failed to parse line in …"]}
```
