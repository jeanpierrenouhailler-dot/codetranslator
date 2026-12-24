# Guest program (Perl side). Runs in the sandbox, next to the code it observes.
#
# Usage: harness.pl compile|calls|tests, with the plan in /opt/ct/plan.json.
# Writes one JSON line per event in /out/result, so that a hang loses only what follows it.
# Values are encoded as harness.py encodes the Python ones: the two sides compare as they are.
# A number of Perl is an integer (IV) or a floating-point number (NV) inside, the same value for the
# language: the comparison treats 5 and 5.0 as the same Perl number (rule PERL_NUMBER).
use strict;
use warnings;
no warnings qw(redefine once);
use B ();
use IPC::Open3 ();
use JSON::PP ();
use Symbol ();

my $LIMIT = 10_000;
my $JSON = JSON::PP->new->utf8->canonical->allow_nonref;
open(my $OUT, ">>:raw", "/out/result") or die "result: $!";
$OUT->autoflush(1);

# exit inside a sub would end the harness: it becomes an error, as SystemExit is on the Python side.
BEGIN {
    *CORE::GLOBAL::exit = sub { my $code = @_ ? $_[0] : 0; die bless({ code => $code }, "CtExit") };
}

sub emit {
    my ($event) = @_;
    print {$OUT} $JSON->encode($event), "\n";
}

sub text {
    my ($value) = @_;
    $value = "" unless defined $value;
    my $copy = "$value";    # the bytes Perl wrote, one character each: harness.py receives the same from the translation
    return length($copy) > $LIMIT ? substr($copy, 0, $LIMIT) : $copy;
}

sub hex_text {
    my ($value) = @_;    # an integer (IV or UV)
    return $value < 0 ? "-0x" . sprintf("%x", -$value) : "0x" . sprintf("%x", $value) if $value != -9223372036854775808;
    return "-0x8000000000000000";
}

sub encode_scalar {
    my ($value) = @_;
    return { t => "null" } unless defined $value;
    return { t => "bool", v => ($value ? JSON::PP::true : JSON::PP::false) } if builtin::is_bool($value);
    return { t => "opaque", v => ref($value) } if ref $value;
    if (builtin::created_as_number($value)) {
        my $flags = B::svref_2object(\$value)->FLAGS;
        my $is_int = ($flags & B::SVf_IOK) && !($flags & B::SVf_NOK);
        return { t => "int", v => hex_text($value) } if $is_int;
        my $nv = $value + 0.0;
        if ($nv != $nv) { return { t => "float", v => "nan" } }
        if ($nv == 9**9**9) { return { t => "float", v => "inf" } }
        if ($nv == -9**9**9) { return { t => "float", v => "-inf" } }
        my $negative_zero = $nv == 0 && sprintf("%g", $nv) eq "-0";
        return { t => "float", v => "-0.0" } if $negative_zero;
        if ($nv == int($nv)) {
            my $digits = sprintf("%.0f", $nv);    # exact: an integral double has an exact decimal writing
            return { t => "float", v => $digits, integral => JSON::PP::true };
        }
        return { t => "float", v => sprintf("%.17g", $nv) };
    }
    my $string = "$value";
    return { t => "opaque", v => "string" } if length($string) > $LIMIT;
    return { t => "string", v => $string };
}

sub encode_list {
    my @items = @_;
    return { t => "opaque", v => "list" } if @items > $LIMIT;
    return { t => "array", v => [map { encode_scalar($_) } @items] };
}

sub error_of {
    my ($error) = @_;
    if (ref($error) eq "CtExit") {
        my $code = $error->{code};
        $code = 0 unless defined $code;
        return { name => "SystemExit", message => "" . (int($code) & 0xFF) };
    }
    return { name => "die", message => text(ref($error) ? "$error" : $error) };
}

sub source_of {
    my ($path) = @_;
    open(my $handle, "<:raw", $path) or die "Can't open $path: $!\n";
    local $/;
    my $code = <$handle>;
    close $handle;
    return $code;
}

# The package a file declares (package Name; at its head), main otherwise.
sub package_of {
    my ($code) = @_;
    return $1 if $code =~ /^\s*package\s+([A-Za-z_][\w:]*)\s*;/m;
    return "main";
}

my %LOADED;

# Loading a file runs its code once, as Python's import does: what it prints goes to the first case.
sub load_file {
    my ($path) = @_;
    return $LOADED{$path} if exists $LOADED{$path};
    my $code = source_of($path);
    my $package = package_of($code);
    my $wrapped = "package main;\n#line 1 \"$path\"\n$code\n;1;\n";
    my $ok = eval $wrapped;    ## no critic (ProhibitStringyEval): the file is loaded as perl would read it
    die $@ unless $ok;
    if ($path =~ /\.pm\z/) {   # a later `use Module` must not load it again
        (my $key = $package) =~ s{::}{/}g;
        $INC{"$key.pm"} = "/work/$path";
    }
    $LOADED{$path} = $package;
    return $package;
}

sub capture_start {
    open(my $saved, ">&", \*STDOUT) or die "dup: $!";
    close STDOUT;
    my $buffer = "";
    open(STDOUT, ">", \$buffer) or die "capture: $!";
    return [$saved, \$buffer];
}

sub capture_end {
    my ($state) = @_;
    my ($saved, $buffer) = @$state;
    close STDOUT;
    open(STDOUT, ">&", $saved) or die "restore: $!";
    return text($$buffer);
}

sub compile_all {
    my ($plan) = @_;
    for my $path (@{ $plan->{files} }) {
        my %event = (path => $path, syntax => undef, compile => undef);
        my $pid = IPC::Open3::open3(my $in, my $out, undef, $^X, (map { "-I$_" } our @PROJECT_INC), "-c", $path);
        close $in;
        my $printed = do { local $/; <$out> } // "";
        waitpid($pid, 0);
        if ($? != 0) {
            my ($first) = grep { /\S/ && !/had compilation errors|BEGIN failed--compilation aborted/ } split /\n/, $printed;
            $first //= "erreur de compilation";
            my $line = $first =~ / line (\d+)[.,]/ ? $1 : "?";
            $first =~ s/ at \S+ line \d+[.,].*//;
            $event{syntax} = $event{compile} = "Ligne $line : " . text($first);
        }
        emit(\%event);
    }
}

sub calls {
    my ($plan) = @_;
    for my $item (@{ $plan->{cases} }) {
        my $id = $item->{id};
        emit({ id => $id, state => "start" });
        my $capture = capture_start();
        my ($package, $code);
        my $loaded = eval {
            $package = load_file($item->{module});
            no strict "refs";
            my $name = "${package}::$item->{function}";
            die "Undefined subroutine &$name called\n" unless defined &{$name};
            $code = \&{$name};
            1;
        };
        if (!$loaded) {
            my $error = $@;
            capture_end($capture);
            emit({ id => $id, state => "unavailable", error => error_of($error) });
            next;
        }
        my @args = @{ $item->{args} };
        my %result;
        my $ok = eval {
            if (($item->{context} // "scalar") eq "list") {
                my @values = $code->(@args);
                $result{value} = encode_list(@values);
            }
            else {
                my $value = $code->(@args);
                $result{value} = encode_scalar($value);
            }
            1;
        };
        if (!$ok) {
            delete $result{value};
            $result{error} = error_of($@);
        }
        my $printed = capture_end($capture);
        emit({ id => $id, state => "done", stdout => $printed, args_after => [map { encode_scalar($_) } @args], %result });
    }
}

sub tests {
    my ($plan) = @_;
    for my $item (@{ $plan->{modules} }) {
        my $key = $item->{key};
        my $package = eval { load_file($item->{module}) };
        if (!defined $package) {
            emit({ id => $key, state => "unavailable", error => error_of($@) });
            next;
        }
        my $code = source_of($item->{module});
        my @names = $code =~ /^sub\s+(test\w*)\b/mgi;
        for my $name (@names) {
            my $test_id = "${key}::$name";
            emit({ id => $test_id, state => "start" });
            no strict "refs";
            my $ok = eval { &{"${package}::$name"}(); 1 };
            if ($ok) {
                emit({ id => $test_id, state => "passed", message => "" });
            }
            else {
                my $error = error_of($@);
                emit({ id => $test_id, state => "failed", message => substr("$error->{name}: $error->{message}", 0, $LIMIT) });
            }
        }
    }
}

my $PLAN = $JSON->decode(source_of("/opt/ct/plan.json"));
# The folders of the project's `use lib`: a module loaded alone finds the others as in its program.
our @PROJECT_INC = @{ $PLAN->{inc} // [] };
unshift @INC, @PROJECT_INC;
my %MODES = (compile => \&compile_all, calls => \&calls, tests => \&tests);
my $mode = $MODES{ $ARGV[0] // "" } or die "mode inconnu\n";
$mode->($PLAN);
emit({ id => "", state => "end" });
