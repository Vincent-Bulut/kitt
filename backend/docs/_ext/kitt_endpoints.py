"""Sphinx directive listing the HTTP endpoints of the KITT API, read from the FastAPI app itself.

Usage in a reST page::

    .. kitt-endpoints::
       :tags: ADMIN, TRANSACTIONS

Without ``:tags:`` every route is listed. Each endpoint gets a short section with its
method and path, the handler (linked to the API reference), the path / query parameters,
the request body model and the response model. Because the content is generated from the
app at build time, the page cannot drift from the code.
"""

from __future__ import annotations

import inspect
import typing
from collections import defaultdict

from docutils import nodes
from docutils.parsers.rst import directives
from docutils.statemachine import StringList
from sphinx.application import Sphinx
from sphinx.util.docutils import SphinxDirective
from sphinx.util.nodes import nested_parse_with_titles


def _type_ref(annotation: object) -> str:
    """reST for a type annotation, cross-referencing classes of the backend package."""
    if annotation is None or annotation is inspect.Parameter.empty:
        return "—"
    origin = typing.get_origin(annotation)
    if origin is typing.Annotated:
        return _type_ref(typing.get_args(annotation)[0])
    if origin is not None:
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        name = getattr(origin, "__name__", str(origin))
        if name in ("Union", "UnionType") and len(args) == 1:
            return f"{_type_ref(args[0])} | None"
        if name == "Literal":
            return " | ".join(f"``{a!r}``" for a in typing.get_args(annotation))
        return f"{name}[{', '.join(_type_ref(a) for a in args)}]"
    module = getattr(annotation, "__module__", "")
    qualname = getattr(annotation, "__qualname__", None)
    if module.startswith("backend.") and qualname:
        return f":py:obj:`~{module}.{qualname}`"
    if qualname:
        return f"``{qualname}``"
    return f"``{annotation}``"


def _param_line(field) -> str:
    info = field.field_info
    required = field.required if hasattr(field, "required") else info.is_required()
    default = "required" if required else f"default ``{info.default!r}``"
    desc = f" — {info.description}" if info.description else ""
    return f"``{field.alias}`` ({_type_ref(info.annotation)}, {default}){desc}"


def _first_paragraph(doc: str | None) -> str:
    if not doc:
        return ""
    return inspect.cleandoc(doc).split("\n\n")[0].replace("\n", " ")


class KittEndpoints(SphinxDirective):
    has_content = False
    option_spec: typing.ClassVar = {"tags": directives.unchanged}

    def run(self) -> list[nodes.Node]:
        from fastapi.routing import APIRoute

        from backend.api.main import api

        wanted = None
        if "tags" in self.options:
            wanted = [t.strip() for t in self.options["tags"].split(",") if t.strip()]

        by_tag: dict[str, list[APIRoute]] = defaultdict(list)
        for route in api.routes:
            if not isinstance(route, APIRoute):
                continue
            tag = (route.tags or ["OTHER"])[0]
            if wanted is None or tag in wanted:
                by_tag[str(tag)].append(route)

        order = wanted or sorted(by_tag)
        lines: list[str] = []
        for tag in order:
            routes = by_tag.get(tag, [])
            if not routes:
                continue
            for route in routes:
                methods = ", ".join(sorted(route.methods - {"HEAD", "OPTIONS"}))
                title = f"{methods} {route.path}"
                endpoint = route.endpoint
                handler = f"{endpoint.__module__}.{endpoint.__qualname__}"
                lines += [title, "~" * len(title), ""]
                summary = _first_paragraph(endpoint.__doc__)
                if summary:
                    lines += [summary, ""]
                lines += [f":Handler: :py:func:`~{handler}`"]
                path_params = route.dependant.path_params
                query_params = route.dependant.query_params
                if path_params:
                    lines += [":Path parameters:"]
                    lines += [f"   - {_param_line(p)}" for p in path_params]
                if query_params:
                    lines += [":Query parameters:"]
                    lines += [f"   - {_param_line(p)}" for p in query_params]
                body = route.dependant.body_params
                if body:
                    rendered = ", ".join(_type_ref(p.field_info.annotation) for p in body)
                    lines += [f":Request body: {rendered}"]
                response = route.response_model
                lines += [f":Response: {_type_ref(response) if response is not None else 'JSON (untyped)'}"]
                lines += [f":Status code: ``{route.status_code or 200}``", ""]

        container = nodes.section()
        container.document = self.state.document
        nested_parse_with_titles(self.state, StringList(lines, source="kitt-endpoints"), container)
        return container.children


def setup(app: Sphinx) -> dict[str, object]:
    app.add_directive("kitt-endpoints", KittEndpoints)
    return {"version": "1.0", "parallel_read_safe": True, "parallel_write_safe": True}
