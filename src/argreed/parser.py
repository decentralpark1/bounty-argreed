"""Read command-line options: flags, options that take a value, and the arguments left over."""

import os
import re


class OptionError(Exception):
    """An option that cannot be defined, or a command line that cannot be read."""

    def __init__(self, message, suggestion=None):
        super().__init__(message)
        self.suggestion = suggestion


_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


def _parse_bool(raw):
    lowered = raw.strip().lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    raise ValueError(raw)


def _distance(a, b):
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (char_a != char_b)))
        previous = current
    return previous[-1]


def closest(name, names):
    """The nearest name within two edits, or None when nothing is close."""
    best = None
    best_distance = None
    for candidate in names:
        distance = _distance(name, candidate)
        if best_distance is None or distance < best_distance:
            best = candidate
            best_distance = distance
    if best is not None and best_distance <= 2 and best_distance < len(best):
        return best
    return None


class Option:
    """One option. A flag is on or off; a value option takes one argument."""

    def __init__(self, name, short=None, value=False, default=None, help="",
                 multiple=False, negatable=False, type=None, choices=None,
                 env=None, required=False):
        if not name or name.startswith("-") or any(char in name for char in "= \t"):
            raise OptionError("invalid option name: %r" % (name,))
        if short is not None and (len(short) != 1 or short in "-= "):
            raise OptionError("invalid short name: %r" % (short,))
        if multiple and default is not None:
            raise OptionError("multiple options take no default: --%s" % name)
        if negatable and value:
            raise OptionError("negatable requires a flag: --%s" % name)
        if type is not None:
            if not value:
                raise OptionError("type requires a value option: --%s" % name)
            if not callable(type):
                raise OptionError("invalid type for --%s: %r" % (name, type))
        if choices is not None:
            if not value:
                raise OptionError("choices requires a value option: --%s" % name)
            if isinstance(choices, (str, bytes)):
                raise OptionError("invalid choices for --%s: %r" % (name, choices))
            choices = tuple(choices)
            if not choices:
                raise OptionError("choices must not be empty: --%s" % name)
        if env is not None:
            if not isinstance(env, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", env):
                raise OptionError("invalid environment variable name: %r" % (env,))
        self.name = name
        self.short = short
        self.value = value
        if multiple:
            self.default = [] if value else 0
        else:
            self.default = default if value else bool(default)
        self.help = help
        self.multiple = multiple
        self.negatable = negatable
        self.type = type
        self.choices = choices
        self.env = env
        self.required = required

    @property
    def key(self):
        return self.name.replace("-", "_")

    def forms(self):
        names = [self.name]
        if self.negatable:
            names.append("no-" + self.name)
        return names

    def spelling(self):
        if self.negatable:
            text = "--[no-]" + self.name
        else:
            text = "--" + self.name
        if self.short:
            text = "-%s, %s" % (self.short, text)
        if self.value:
            if self.choices is not None:
                metavar = "{" + ",".join(str(c) for c in self.choices) + "}"
            else:
                metavar = self.name.upper().replace("-", "_")
            text += " " + metavar
        if self.multiple:
            text += " ..."
        return text

    def convert(self, raw, env=None):
        result = raw
        if self.type is not None:
            try:
                result = self.type(raw)
            except OptionError:
                raise
            except Exception:
                if env is not None:
                    raise OptionError(
                        "environment variable %s: invalid value %r" % (env, raw))
                raise OptionError(
                    "option --%s: invalid value %r" % (self.name, raw))
        if self.choices is not None and result not in self.choices:
            if env is not None:
                raise OptionError(
                    "environment variable %s: invalid value %r" % (env, raw))
            raise OptionError(
                "option --%s: invalid choice %r (choose from %s)"
                % (self.name, raw, ", ".join(str(c) for c in self.choices)))
        return result


class Parser:
    """A set of options, and the code that reads a command line against them."""

    def __init__(self, prog, description="", abbrev=True, environ=None):
        self.prog = prog
        self.description = description
        self.abbrev = abbrev
        self.environ = os.environ if environ is None else environ
        self.options = []

    def add_option(self, name, short=None, **settings):
        option = Option(name, short, **settings)
        for other in self.options:
            if other.key == option.key:
                raise OptionError("duplicate option: --%s" % option.name)
            if option.short and other.short == option.short:
                raise OptionError("duplicate option: -%s" % option.short)
            if set(other.forms()) & set(option.forms()):
                raise OptionError("duplicate option: --%s" % option.name)
        self.options.append(option)
        return option

    def _long_forms(self):
        forms = []
        for option in self.options:
            forms.append((option.name, option, False))
            if option.negatable:
                forms.append(("no-" + option.name, option, True))
        return forms

    def find_long(self, name):
        forms = self._long_forms()
        for form, option, negated in forms:
            if form == name:
                return option, negated
        if self.abbrev and name:
            matches = [(form, option, negated) for form, option, negated in forms
                       if form.startswith(name)]
            if len(matches) == 1:
                return matches[0][1], matches[0][2]
            if len(matches) > 1:
                raise OptionError(
                    "ambiguous option: --%s (could be %s)"
                    % (name, ", ".join("--" + form for form, _, _ in matches)))
        suggestion = closest(name, [form for form, _, _ in forms])
        if suggestion is not None:
            raise OptionError(
                "unknown option: --%s (did you mean --%s?)" % (name, suggestion),
                suggestion="--" + suggestion)
        raise OptionError("unknown option: --%s" % name)

    def find_short(self, char):
        for option in self.options:
            if option.short == char:
                return option
        raise OptionError("unknown option: -%s" % char)

    def defaults(self):
        values = {}
        for option in self.options:
            if option.multiple and option.value:
                values[option.key] = []
            else:
                values[option.key] = option.default
        return values

    def _store(self, values, option, converted):
        if option.multiple and option.value:
            values[option.key].append(converted)
        else:
            values[option.key] = converted

    def _flag(self, values, option, negated=False):
        if option.multiple:
            values[option.key] += -1 if negated else 1
        else:
            values[option.key] = not negated

    def parse(self, argv):
        values = self.defaults()
        seen = set()
        rest = []
        index = 0
        only_positional = False
        while index < len(argv):
            arg = argv[index]
            index += 1
            if only_positional or arg == "-" or not arg.startswith("-"):
                rest.append(arg)
                continue
            if arg == "--":
                only_positional = True
                continue
            if arg.startswith("--"):
                body = arg[2:]
                if "=" in body:
                    name, given = body.split("=", 1)
                else:
                    name, given = body, None
                option, negated = self.find_long(name)
                seen.add(option.key)
                if not option.value:
                    if given is not None:
                        raise OptionError(
                            "option --%s takes no value" % ("no-" + option.name if negated else option.name))
                    self._flag(values, option, negated)
                    continue
                if given is None:
                    if index >= len(argv):
                        raise OptionError(
                            "option --%s needs a value" % option.name)
                    given = argv[index]
                    index += 1
                self._store(values, option, option.convert(given))
                continue
            cluster = arg[1:]
            position = 0
            while position < len(cluster):
                char = cluster[position]
                option = self.find_short(char)
                seen.add(option.key)
                if not option.value:
                    self._flag(values, option)
                    position += 1
                    continue
                remainder = cluster[position + 1:]
                if remainder.startswith("="):
                    given = remainder[1:]
                elif remainder:
                    given = remainder
                elif index < len(argv):
                    given = argv[index]
                    index += 1
                else:
                    raise OptionError("option -%s needs a value" % char)
                self._store(values, option, option.convert(given))
                position = len(cluster)
        for option in self.options:
            if option.key in seen:
                continue
            raw = self.environ.get(option.env) if option.env else None
            if raw:
                if not option.value:
                    try:
                        parsed = _parse_bool(raw)
                    except ValueError:
                        raise OptionError(
                            "environment variable %s: invalid value %r"
                            % (option.env, raw))
                    if option.multiple:
                        values[option.key] = 1 if parsed else 0
                    else:
                        values[option.key] = parsed
                else:
                    converted = option.convert(raw, env=option.env)
                    if option.multiple:
                        values[option.key] = [converted]
                    else:
                        values[option.key] = converted
                continue
            if option.required:
                raise OptionError(
                    "missing required option: --%s" % option.name)
        return values, rest

    def usage(self):
        lines = ["usage: %s [options] [args]" % self.prog]
        if self.description:
            lines += ["", self.description]
        if self.options:
            lines += ["", "options:"]
            spellings = [option.spelling() for option in self.options]
            width = max(len(spelling) for spelling in spellings)
            for option, spelling in zip(self.options, spellings):
                text = option.help or ""
                if option.env is not None:
                    note = "[env: %s]" % option.env
                    text = (text + " " + note) if text else note
                line = "  " + spelling
                if text:
                    line = line.ljust(width + 4) + text
                lines.append(line)
        return "\n".join(lines) + "\n"
