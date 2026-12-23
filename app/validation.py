"""Static checks against the task. No evaluation, database connection or imports from model output."""
import ast
import builtins
import re
import symtable

from .tasks import code_block, has_solution

_NAME = r"[A-Za-z_][A-Za-z_0-9]*"
_SCHEMA = re.compile(
    rf"\b(?:таблиц[ауые]|table)\s+(?:[\x60\"]?({_NAME})[\x60\"]?\s*)?"
    rf"(?:(?:с\s+|with\s+)?(?:полями|поля|столбцами|колонками|columns|fields)\s*[:—-]?\s*|\()"
    rf"([\x60\"]?{_NAME}[\x60\"]?(?:(?:\s*,\s*(?:and\s+)?|\s+(?:и|and)\s+)[\x60\"]?{_NAME}[\x60\"]?)+)",
    re.I,
)
_SIGNATURE = re.compile(r"(?m)^\s*(?:async\s+)?def\s+([a-zA-Z_]\w*)\s*\(([^()\n]*)\)")


def schemas(text):
    result = {}
    for match in _SCHEMA.finditer(text):
        if re.match(r"[ \t]+[A-Za-z_]",text[match.end():]):
            # A spaced identifier or type annotation means we only saw part of the list.
            continue
        fields = [f.lower() for f in re.findall(_NAME, match[2]) if f.lower() != "and"]
        if len(fields) >= 2:
            result[(match[1] or "").lower()] = fields
    return result


def constraints(text, sql):
    if sql:
        tables = schemas(text)
        if tables:
            names = ", ".join(f"{name or '(имя не указано)'}({', '.join(cols)})" for name, cols in tables.items())
            return " Используй точную схему, не сокращай имена полей. " + names
    elif m := _SIGNATURE.search(text):
        return " Сохрани имя функции и параметры без переименования. " + m[0].strip()
    return ""


def _sql_issue(source, tables):
    if not tables or not re.match(r"\s*(?:--[^\n]*\n\s*)*(?:select|with)\b", source, re.I):
        return ""
    from sqlglot import parse, exp
    from sqlglot.errors import SqlglotError
    from sqlglot.optimizer.qualify import qualify
    from sqlglot.optimizer.scope import traverse_scope

    try:
        for query in parse(source, read="postgres"):
            if not isinstance(query, exp.Query):
                continue
            physical = {table.name.lower() for scope in traverse_scope(query)
                        for table in scope.sources.values() if isinstance(table, exp.Table)}
            if not physical:
                return "В запросе нет исходной таблицы."
            db = tables.copy()
            if "" in db and len(physical - db.keys()) == 1:
                db[next(iter(physical - db.keys()))] = db.pop("")
            unknown = physical - db.keys()
            if unknown:
                return "Неизвестная таблица " + ", ".join(sorted(unknown))[:120]
            qualify(query, dialect="postgres", schema={
                name: dict.fromkeys(cols, "UNKNOWN") for name, cols in db.items() if name
            })
    except (SqlglotError, ValueError, RecursionError) as exc:
        names = re.findall(r"['\x60]\x22?([a-z_]\w*)\x22?['\x60]", str(exc), re.I)
        return ("Проверьте поле " + names[0] if names else "Не удалось сопоставить SQL со схемой.")
    return ""


def _python_issue(source, question):
    try:
        tree = ast.parse(source)
        symbols = symtable.symtable(source, "<answer>", "exec")
    except (SyntaxError, ValueError, RecursionError):
        return "Неполный код Python."
    functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if "LeetCode. Используй класс Solution." in question and not any(
            isinstance(c,ast.ClassDef) and c.name == "Solution" and
            any(f in functions and f.name != "__init__" for f in c.body) for c in tree.body):
        return "Ожидается метод класса Solution."
    if any(isinstance(n, ast.ClassDef) and all(isinstance(s, ast.Pass) for s in n.body) for n in tree.body):
        return "В ответе осталась пустая заготовка класса."
    if m := _SIGNATURE.search(question):
        params = [s.strip().split(":")[0].split("=")[0].strip() for s in m[2].split(",")]
        # Generic type annotations can contain commas. Use Python's own parser when possible.
        try:
            expected = ast.parse("def f(" + m[2] + "): pass").body[0].args
            params = [p.arg for p in expected.posonlyargs + expected.args + expected.kwonlyargs]
        except SyntaxError:
            params = [p for p in params if p.isidentifier()]
        if not any(fn.name == m[1] and [p.arg for p in fn.args.posonlyargs + fn.args.args +
                                      fn.args.kwonlyargs] == params for fn in functions):
            return "Изменена сигнатура " + m[1]
        if "self" in params and re.search(r"\bclass Solution\b", question) and not any(
                isinstance(c,ast.ClassDef) and c.name == "Solution" and
                any(f in functions and f.name == m[1] for f in c.body) for c in tree.body):
            return "Ожидается метод класса Solution."
    known = set(vars(builtins)) | {"__name__", "__file__", "__class__", "ListNode", "TreeNode", "Node"}
    known.update(s.get_name() for s in symbols.get_symbols() if s.is_assigned() or s.is_imported())
    # Platforms sometimes supply types outside the snippet.
    known.update(re.findall(r"\bclass\s+([a-zA-Z_]\w*)", question))
    scopes = [symbols]
    while scopes:
        scope = scopes.pop()
        scopes.extend(scope.get_children())
        for s in scope.get_symbols():
            if s.is_global() and s.is_referenced() and s.get_name() not in known:
                return "Не определено имя " + s.get_name()
    return ""


def solution_issue(text, question, sql):
    if not has_solution(text, sql=sql):
        return "Нужен законченный блок кода."
    source = code_block(text).strip()
    if sql:
        return _sql_issue(source, schemas(question))
    if (re.search(r"^\x60{3}(?:py|python3?)\b", text, re.M | re.I) or
            re.match(r"(?:async )?def\s|class\s+\w+\s*[:(]|from\s+[\w.]+\s+import\s", source) or
            _SIGNATURE.search(question)):
        return _python_issue(source, question)
    return ""
