"""The household's own additions to Wardrowbe. See CUSTOM.md in the repository root.

The upstream project is the core and stays as close to upstream as possible, so that its
updates keep merging. Everything of our own lives here, in three layers:

- plugs.py    the only thing core files import; every call site is one or two lines
- core.py     the only file that imports core code; upstream changes are absorbed here
- modules/    one package per feature, listed in modules/__init__.py
"""
