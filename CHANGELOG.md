# Changelog

## 1.7.0 (2026-12-13)

The first release in a while: a round of fixes for crashes and hangs, and objexplore no longer runs your code just to list an object's attributes.

### Changed
- **Properties and other code-running attributes are read only when you highlight them.** Opening an object used to read every attribute up front. That ran every property, every descriptor (such as ORM columns and relationships) and `__getattr__`, which could mean database queries, network calls or other side effects. Unread rows now show as `name (property)`, `(descriptor)` or `(dynamic)` in yellow. If reading one raises, the row turns red and the exception becomes its value, so you can inspect it.
- The type filters skip attributes that haven't been read yet, instead of running them to find their type.
- The root object is now labelled with the name of the variable you passed in, by looking it up in your variables. The old guess was often wrong when run from a script. You can also set the label yourself with `explore(obj, name="...")`.

### Fixed
- Objects whose `__repr__`, `__len__`, `__dir__`, properties or docstrings raise no longer crash the explorer.
- Large containers no longer hang. A 200,000-item list used to never finish drawing; it now opens in under a second.
- `defaultdict`, `OrderedDict` and `Counter` showed an empty dict view. `frozenset` items weren't listed.
- Exploring a plain module (one that isn't a package, such as `os`) no longer tries to import `<module>.<every top-level module on sys.path>`.
- Empty containers are dimmed again. The check that detects them never matched.
- Docstrings and dict keys containing `[brackets]` are no longer misread as rich formatting.
- Python 3.12 and later no longer show `SyntaxWarning: invalid escape sequence`.
- Pressing Esc and another key quickly in the search box no longer inserts escape characters into the query.
- After an error, the border flashes red and then turns blue again, instead of staying red.
- Resizing the terminal after quitting no longer redraws the explorer over your REPL.
- Installing from source (an sdist or a git checkout) no longer fails when `rich` isn't already installed.
- The "report an issue" link is properly encoded.

### Dependencies
- Requires Python 3.9 or later, and is tested on 3.9 through 3.15.
- `blessed>=1.17.12,<1.40`, loosened from an exact pin on 1.17.12. blessed 1.40 and later query the terminal at startup and wait up to 5 seconds when it doesn't answer, so they're excluded for now.
- `rich>=11.0.0`, raised from 10.9.0.
