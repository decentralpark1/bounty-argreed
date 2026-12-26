"""Read command-line options: flags, options that take a value, and the arguments left over."""

import os
import re


class OptionError(Exception):
    """An option that cannot be defined, or a command line that cannot be read."""


_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off", ""}


def _parse_bool(raw):
    lowered = raw.strip().lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    raise ValueError(raw)


class Option:
    """One option. A flag is on or off; a value option takes one argument."""

    def __init__(self, name, short=None, value=False, default=None, help="",
                 multiple=False, negatable=False, type=None, choices=None,
                 env=None, required=False):
        if not name or name.startswith("-") or any(char in name for char in "= \t"):
            raise OptionError("invalid option name: %r" % (name,))
        if short is not None and (len(short) != 1 or short in "-= "):
            raise OptionError("invalid short name: %r" % (short,))
        if multiple and not value:
            raise OptionError("multiple requires a value option: --%s" % name)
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
            self.default = list(default) if default is not None else []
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

    def metavar(self):
        if self.choices is not None:
            text = "{" + ",".join(str(choice) for choice in self.choices) + "}"
        else:
            text = self.name.upper().replace("-", "_")
        if self.multiple:
            text += "..."
        return text

    def spelling(self):
        if self.negatable:
            text = "--[no-]" + self.name
        else:
            text = "--" + self.name
        if self.short:
            text = "-%s, %s" % (self.short, text)
        if self.value:
            text += " " + self.metavar()
        return text

    def convert(self, raw, label=None):
        label = label or ("--" + self.name)
        result = raw
        if self.type is not None:
            try:
                if self.type is bool:
                    result = _parse_bool(raw)
                else:
                    result = self.type(raw)
            except OptionError:
                raise
            except Exception:
                type_name = getattr(self.type, "__name__", str(self.type))
                raise OptionError(
                    "invalid value for %s: %r (expected %s)" % (label, raw, type_name))
        if self.choices is not None and result not in self.choices:
            raise OptionError(
                "invalid value for %s: %r (choose from %s)"
                % (label, raw, ", ".join(str(choice) for choice in self.choices)))
        return result


def _distance(a, b):
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (char_a != char_b)))
        previous = current
    return previous[-1]


class Parser:
    """A set of options, and the code that reads a command line against them."""

    def __init__(self, prog, description=""):
        self.prog = prog
        self.description = description
        self.options = []

    def add_option(self, name, short=None, **settings):
        option = Option(name, short, **settings)
        for other in self.options:
            if other.key == option.key:
                raise OptionError("duplicate option: --%s" % option.name)
            if option.short and other.short == option.short:
                raise OptionError("duplicate option: -%s" % option.short)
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
        for form, option, negated in self._long_forms():
            if form == name:
                return option, negated
        matches = [(form, option, negated)
                   for form, option, negated in self._long_forms()
                   if form.startswith(name)]
        # One option reached through both its forms still counts once per form;
        # distinct forms are what make a prefix ambiguous.
        if len(matches) == 1:
            return matches[0][1], matches[0][2]
        if len(matches) > 1:
            raise OptionError(
                "ambiguous option: --%s (could be %s)"
                % (name, ", ".join("--" + form for form, _, _ in matches)))
        best = None
        best_distance = None
        for form, option, negated in self._long_forms():
            distance = _distance(name, form)
            if best_distance is None or distance < best_distance:
                best = form
                best_distance = distance
        if best is not None and best_distance <= 2:
            raise OptionError(
                "unknown option: --%s (did you mean --%s?)" % (name, best))
        raise OptionError("unknown option: --%s" % name)

    def find_short(self, char):
        for option in self.options:
            if option.short == char:
                return option
        raise OptionError("unknown option: -%s" % char)

    def defaults(self):
        values = {}
        for option in self.options:
            if option.multiple:
                values[option.key] = list(option.default)
            else:
                values[option.key] = option.default
        return values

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
                            "option --%s does not take a value" % name)
                    values[option.key] = not negated
                    continue
                if given is None:
                    if index >= len(argv):
                        raise OptionError(
                            "option --%s requires a value" % name)
                    given = argv[index]
                    index += 1
                converted = option.convert(given)
                if option.multiple:
                    values[option.key].append(converted)
                else:
                    values[option.key] = converted
                continue
            # Short options, possibly clustered: -abc, -ovalue, -o=value.
            cluster = arg[1:]
            position = 0
            while position < len(cluster):
                char = cluster[position]
                option = self.find_short(char)
                seen.add(option.key)
                if not option.value:
                    values[option.key] = True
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
                    raise OptionError("option -%s requires a value" % char)
                converted = option.convert(given)
                if option.multiple:
                    values[option.key].append(converted)
                else:
                    values[option.key] = converted
                position = len(cluster)
        for option in self.options:
            if option.key in seen:
                continue
            if option.env is not None and option.env in os.environ:
                raw = os.environ[option.env]
                label = ("--%s from environment variable %s"
                         % (option.name, option.env))
                if not option.value:
                    try:
                        values[option.key] = _parse_bool(raw)
                    except ValueError:
                        raise OptionError(
                            "invalid value for %s: %r" % (label, raw))
                else:
                    converted = option.convert(raw, label)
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
