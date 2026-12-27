#!/usr/bin/env perl
# Runs SpamAssassin behind the Sandpost engine protocol (see protocol/README.md).
use strict;
use warnings;

use File::Copy qw(copy);
use FindBin;
use lib "$FindBin::RealBin/modules", "$FindBin::RealBin/spamassassin";
use Getopt::Long;
use JSON::PP;
use Mail::SpamAssassin;

use constant PROTOCOL            => 1;
use constant MAXIMUM_MESSAGE     => 64 * 1024 * 1024;
use constant MAXIMUM_LINE        => 64 * 1024;
use constant MAXIMUM_DESCRIPTION => 1024;

my %option;
GetOptions(\%option, 'state=s', 'rules=s@', 'without-default-rules', 'validate') && $option{state} && -d $option{state}
  or die "usage: engine.pl --state <directory> [--rules <directory>]... [--without-default-rules] [--validate]\n";

# Responses get a handle of their own, so nothing SpamAssassin prints can end up among them.
open(my $responses, '>&', \*STDOUT) or die "cannot duplicate standard output: $!\n";
open(STDOUT, '>&', \*STDERR) or die "cannot redirect standard output: $!\n";
binmode $responses;
binmode STDIN;
$responses->autoflush(1);
my $json = JSON::PP->new->utf8->canonical;

if ($option{validate}) {
    validate();
    exit 0;
}
serve();
exit 0;

# Create SpamAssassin with the packaged rules, unless they are turned off, followed by the user's directories in the order given.
# Nothing outside the package, the state directory and the user's rules is read, and no network test runs.
sub create_engine {
    my @user_rules = grep { -d } @{ $option{rules} // [] };
    if (!@user_rules) {
        # Without a directory SpamAssassin would look for the rules of the system.
        @user_rules = ("$option{state}/no-rules");
        mkdir $user_rules[0];
    }
    my $rules = "$FindBin::RealBin/rules";
    $rules = without_rules($rules) if $option{'without-default-rules'};
    return Mail::SpamAssassin->new({
        rules_filename      => $rules,
        # SpamAssassin reads several directories from one value with this separator. The last one read wins.
        site_rules_filename => join("\0", @user_rules),
        userprefs_filename  => "$option{state}/user_prefs",
        userstate_dir       => $option{state},
        dont_copy_prefs     => 1,
        local_tests_only    => 1,
        # Before the user's files, so they can still turn learning on.
        pre_config_text     => "use_bayes 0\n",
    });
}

# Copy only what the user's rules may need, the plugins and the list of public domains, and return the directory.
sub without_rules {
    my ($rules) = @_;
    my $directory = "$option{state}/without-rules";
    mkdir $directory;
    opendir(my $entries, $rules) or die "cannot read $rules: $!\n";
    for my $name (grep { /\.pre\z/ || $_ eq '20_aux_tlds.cf' } readdir $entries) {
        copy("$rules/$name", "$directory/$name") or die "cannot copy $name: $!\n";
    }
    closedir $entries;
    return $directory;
}

# Report every problem SpamAssassin finds in the rules.
sub validate {
    my $log = "$option{state}/validate.log";
    open(my $diagnostics, '>&', \*STDERR) or die "cannot duplicate standard error: $!\n";
    open(STDERR, '>', $log) or die "cannot write $log: $!\n";
    my $count = eval { create_engine()->lint_rules() };
    my $failure = $@;
    open(STDERR, '>&', $diagnostics) or die "cannot restore standard error: $!\n";

    my @problems;
    if (open(my $lines, '<', $log)) {
        while (my $line = <$lines>) {
            $line =~ s/[\r\n]+\z//;
            push @problems, text($line) if $line =~ /\S/;
        }
        close $lines;
    }
    unlink $log;
    push @problems, text($failure) if $failure;
    my $valid = !$failure && !$count;
    push @problems, 'the rules are not valid' if !$valid && !@problems;
    respond({
        type     => 'validation',
        valid    => $valid ? JSON::PP::true : JSON::PP::false,
        problems => $valid ? [] : \@problems,
    });
}

# Answer requests until standard input closes.
sub serve {
    my $hello = read_request() or return;
    if (($hello->{type} // '') ne 'hello' || ($hello->{protocol} // 0) != PROTOCOL) {
        respond({ type => 'error', message => 'unsupported protocol' });
        return;
    }
    my $engine = create_engine();
    $engine->compile_now(0, 1);
    respond({
        type     => 'ready',
        protocol => PROTOCOL,
        engine   => 'spamassassin',
        version  => Mail::SpamAssassin::Version(),
    });

    while (my $request = read_request()) {
        my $length = $request->{length};
        # Without a usable length the next request cannot be found, so the engine stops.
        die "invalid request\n"
          if ($request->{type} // '') ne 'check' || ($length // '') !~ /\A[0-9]+\z/ || $length > MAXIMUM_MESSAGE;
        my $message = read_bytes($length);
        my $response = eval { check($engine, $message) };
        $response = { type => 'error', message => text($@ || 'the check failed') } if !$response;
        $response->{id} = $request->{id};
        respond($response);
    }
}

# Check one message and translate the result.
sub check {
    my ($engine, $message) = @_;
    my $mail   = $engine->parse($message);
    my $status = $engine->check($mail);
    my $scores = $status->get_names_of_tests_hit_with_scores_hash();
    my @findings = map {
        {
            name        => $_,
            score       => 0 + $scores->{$_},
            description => text($status->{conf}->get_description_for_rule($_) // ''),
        }
    } sort keys %$scores;
    my $result = {
        type  => 'result',
        score => {
            value     => 0 + $status->get_score(),
            threshold => 0 + $status->get_required_score(),
        },
        engine_verdict => { is_spam => $status->is_spam() ? JSON::PP::true : JSON::PP::false },
        findings       => \@findings,
    };
    $status->finish();
    $mail->finish();
    return $result;
}

# Read one JSON line, or nothing when standard input is closed.
sub read_request {
    my $line = '';
    while (1) {
        my $count = read(STDIN, my $byte, 1);
        die "cannot read a request: $!\n" if !defined $count;
        return if !$count;
        last if $byte eq "\n";
        $line .= $byte;
        die "the request is too long\n" if length $line > MAXIMUM_LINE;
    }
    my $request = $json->decode($line);
    die "invalid request\n" if ref $request ne 'HASH';
    return $request;
}

# Read exactly the given number of bytes.
sub read_bytes {
    my ($length) = @_;
    my $bytes = '';
    while (length $bytes < $length) {
        my $count = read(STDIN, $bytes, $length - length $bytes, length $bytes);
        die "the message is incomplete\n" if !$count;
    }
    return $bytes;
}

# Turn bytes from SpamAssassin into bounded text.
sub text {
    my ($value) = @_;
    utf8::decode($value);
    $value =~ s/\s+\z//;
    return substr($value, 0, MAXIMUM_DESCRIPTION);
}

sub respond {
    my ($response) = @_;
    print {$responses} $json->encode($response), "\n" or die "cannot write a response: $!\n";
}
