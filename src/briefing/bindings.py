"""입력 소스의 이름 결합만 추적한다. 런타임 객체나 호출 인수는 읽지 않는다."""

import ast


class Locals(ast.NodeVisitor):
    """함수의 지역 이름은 대입문 이전에도 외부 이름을 가린다."""

    def __init__(self):
        self.names = set()

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.names.add(node.id)

    def visit_alias(self, node):
        self.names.add(node.asname or node.name.split(".")[0])

    def visit_ExceptHandler(self, node):
        if node.name:
            self.names.add(node.name)
        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        self.names.add(node.name)

    visit_AsyncFunctionDef = visit_ClassDef = visit_FunctionDef

    def visit_Lambda(self, node):
        pass

    visit_ListComp = visit_SetComp = visit_DictComp = visit_GeneratorExp = visit_Lambda


class Bindings(ast.NodeVisitor):
    def __init__(self, path, register):
        self.path = path
        self.register = register
        self.env = {}
        self.enclosing = None
        self.guarded = 0

    def visit_Import(self, node):
        for a in node.names:
            local = a.asname or a.name.split(".")[0]
            module = (
                (node.module + ".")
                if isinstance(node, ast.ImportFrom) and node.module
                else ""
            )
            full = module + a.name
            if a.name == "*":
                self.env.clear()
                continue
            dep = (
                None
                if getattr(node, "level", 0)
                else self.register(full, f"{self.path}:{node.lineno}")
            )
            self.env[local] = (
                (dep, full.split(".")[-1]) if dep and not self.guarded else None
            )

    visit_ImportFrom = visit_Import

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.env.pop(node.id, None)

    def visit_ExceptHandler(self, node):
        self.env.pop(node.name, None)
        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        for expr in (
            getattr(node, "decorator_list", [])
            + node.args.defaults
            + node.args.kw_defaults
        ):
            if expr:
                self.visit(expr)
        if hasattr(node, "name"):
            self.env.pop(node.name, None)
        outer, parent, guarded = self.env, self.enclosing, self.guarded
        local = Locals()
        body = node.body if isinstance(node.body, list) else [node.body]
        for line in body:
            local.visit(line)
        for arg in ast.iter_child_nodes(node.args):
            if isinstance(arg, ast.arg):
                local.names.add(arg.arg)
        scope = outer if parent is None else parent
        self.env = {k: v for k, v in scope.items() if k not in local.names}
        self.enclosing, self.guarded = None, 0
        for line in body:
            self.visit(line)
        self.env, self.enclosing, self.guarded = outer, parent, guarded

    visit_AsyncFunctionDef = visit_Lambda = visit_FunctionDef

    def visit_ClassDef(self, node):
        for expr in node.decorator_list + node.bases:
            self.visit(expr)
        outer, parent = self.env, self.enclosing
        self.enclosing = outer if parent is None else parent
        self.env = self.enclosing.copy()
        for line in node.body:
            self.visit(line)
        self.env, self.enclosing = outer, parent
        self.env.pop(node.name, None)

    def visit_ListComp(self, node):
        self.visit(node.generators[0].iter)
        outer = self.env
        self.env = (outer if self.enclosing is None else self.enclosing).copy()
        for i, gen in enumerate(node.generators):
            if i:
                self.visit(gen.iter)
            self.visit(gen.target)
            for expr in gen.ifs:
                self.visit(expr)
        for field in ("elt", "key", "value"):
            if hasattr(node, field):
                self.visit(getattr(node, field))
        self.env = outer

    visit_SetComp = visit_DictComp = visit_GeneratorExp = visit_ListComp

    def visit_If(self, node):
        # 분기 후 어느 import가 유효한지 확정할 수 없을 때 보수적으로 생략한다.
        self.guarded += 1
        self.generic_visit(node)
        self.guarded -= 1

    visit_For = visit_AsyncFor = visit_While = visit_Try = visit_Match = (
        visit_TryStar
    ) = visit_If

    def visit_Assign(self, node):
        self.visit(node.value)
        for target in node.targets if hasattr(node, "targets") else [node.target]:
            self.visit(target)

    visit_NamedExpr = visit_Assign

    def visit_Call(self, node):
        expr = node.func
        while isinstance(expr, ast.Attribute):
            expr = expr.value
        bound = self.env.get(expr.id) if isinstance(expr, ast.Name) else None
        if bound:
            dep, original = bound
            api = getattr(node.func, "attr", original)
            where = f"{self.path}:{node.lineno}"
            dep.calls.setdefault(api, []).append(where)
            dep.expressions[(api, where)] = ast.unparse(node.func) + "(…)"
        self.generic_visit(node)
