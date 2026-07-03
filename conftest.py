"""Ensures the project root is importable so tests can `import indicators` etc.

pytest adds the rootdir (where this file lives) to sys.path automatically by
virtue of being a conftest.py at the project root.
"""
