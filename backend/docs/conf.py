"""Sphinx configuration for the KITT backend documentation.

Build from the project root:

    uv run --project backend --group docs sphinx-build -W --keep-going backend/docs backend/docs/_build/html

Importing the package needs no running database: SQLAlchemy creates its engine lazily
and only connects on first use.
"""

import os
import sys
from datetime import date
from pathlib import Path

DOCS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DOCS_DIR.parents[1]

# `backend.api.*` imports resolve from the project root, as in Docker (PYTHONPATH=/app)
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(DOCS_DIR / "_ext"))

# Importing backend.api.main configures logging at INFO: keep the build output readable
os.environ.setdefault("LOG_LEVEL", "WARNING")

# -- Project -----------------------------------------------------------------

project = "KITT backend"
author = "Vincent Bulut"
copyright = f"{date.today().year}, {author}"
release = "0.1.0"
version = release

# -- General -----------------------------------------------------------------

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx.ext.intersphinx",
    "sphinx.ext.mathjax",
    "sphinx.ext.todo",
    "sphinxcontrib.autodoc_pydantic",
    "sphinx_copybutton",
    "myst_parser",
    "kitt_endpoints",
]

source_suffix = {".rst": "restructuredtext", ".md": "markdown"}
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]
default_role = "py:obj"

# -- autodoc -----------------------------------------------------------------

# Sphinx 9 rewrote autodoc; autodoc-pydantic still plugs into the class-based documenters,
# which ``automodule`` only uses for members with this switch on.
autodoc_use_legacy_class_based = True
autodoc_default_options = {
    "members": True,
    "undoc-members": True,
    "show-inheritance": True,
    "member-order": "bysource",
}
autodoc_typehints = "description"
autodoc_typehints_description_target = "documented_params"
autodoc_typehints_format = "short"
autodoc_preserve_defaults = True
autoclass_content = "class"

# Google-style docstrings
napoleon_google_docstring = True
napoleon_numpy_docstring = False
napoleon_use_rtype = False
napoleon_use_ivar = True
napoleon_attr_annotations = True

# -- autodoc-pydantic ----------------------------------------------------------

autodoc_pydantic_model_show_json = False
autodoc_pydantic_model_show_config_summary = False
autodoc_pydantic_model_show_validator_summary = True
autodoc_pydantic_model_show_validator_members = True
autodoc_pydantic_model_show_field_summary = True
autodoc_pydantic_model_member_order = "bysource"
autodoc_pydantic_field_list_validators = False
autodoc_pydantic_field_show_constraints = True
autodoc_pydantic_model_undoc_members = True
autodoc_pydantic_model_members = True

# -- intersphinx -------------------------------------------------------------

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "numpy": ("https://numpy.org/doc/stable/", None),
    "pandas": ("https://pandas.pydata.org/docs/", None),
    "scipy": ("https://docs.scipy.org/doc/scipy/", None),
    "sqlalchemy": ("https://docs.sqlalchemy.org/en/20/", None),
    "pydantic": ("https://docs.pydantic.dev/latest/", None),
}
intersphinx_timeout = 10

# Third-party types that intersphinx cannot resolve: not worth a warning
nitpick_ignore_regex = [
    (r"py:.*", r"(fastapi|starlette|cachetools|yfinance|requests)\..*"),
]

# -- MyST --------------------------------------------------------------------

myst_enable_extensions = ["dollarmath", "amsmath", "colon_fence", "deflist"]
myst_heading_anchors = 3

# -- HTML --------------------------------------------------------------------

html_theme = "furo"
html_title = "KITT backend"
html_static_path = ["_static"]
html_css_files = ["custom.css"]
html_theme_options = {
    "source_repository": "https://github.com/Vincent-Bulut/kitt/",
    "source_branch": "main",
    "source_directory": "backend/docs/",
}

todo_include_todos = True
