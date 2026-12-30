import ast
import operator

from pysyslink_toolkit.PropertyExpressions import UnevaluatedExpression


def _to_text(value):
    """The texts are drawn in the diagram, where 0.3333333333333333 is too long"""
    return f"{value:.6g}" if isinstance(value, float) else str(value)


class SafeEvaluator(ast.NodeVisitor):
    def __init__(self, variables):
        self.variables = variables

        # Supported operators
        self.bin_ops = {
            ast.Add: operator.add,
            ast.Sub: operator.sub,
            ast.Mult: operator.mul,
            ast.Div: operator.floordiv,  # ports should be int
            ast.Mod: operator.mod,
        }

        self.unary_ops = {
            ast.UAdd: operator.pos,
            ast.USub: operator.neg,
            ast.Not: operator.not_,
        }

        self.comparisons = {
            ast.Eq: operator.eq,
            ast.NotEq: operator.ne,
            ast.Lt: operator.lt,
            ast.LtE: operator.le,
            ast.Gt: operator.gt,
            ast.GtE: operator.ge,
            ast.In: lambda x, y: x in y,
            ast.NotIn: lambda x, y: x not in y,
        }

        # Supported functions
        self.functions = {
            "length": lambda x: len(x),
            "len": lambda x: len(x),
            "max": max,
            "min": min,
            "abs": abs,
            "int": int,
            "range": range,
            "str": _to_text,
        }

    def visit(self, node):
        return super().visit(node)

    def visit_text(self, node):
        """For the places where the value is only written as a text, so it can be an expression without evaluating"""
        if isinstance(node, ast.Name) and isinstance(self.variables.get(node.id), UnevaluatedExpression):
            return str(self.variables[node.id])
        return self.visit(node)

    def visit_Expression(self, node):
        return self.visit_text(node.body)

    def visit_Constant(self, node):
        return node.value

    def visit_Name(self, node):
        if node.id not in self.variables:
            raise ValueError(f"Unknown variable: {node.id}")
        if isinstance(self.variables[node.id], UnevaluatedExpression):
            raise ValueError(f"The value of {node.id} is not known")
        return self.variables[node.id]

    def visit_BinOp(self, node):
        op_type = type(node.op)
        visit = self.visit_text if op_type is ast.Add else self.visit
        left, right = visit(node.left), visit(node.right)

        if op_type not in self.bin_ops:
            raise ValueError(f"Unsupported operator: {op_type}")

        return self.bin_ops[op_type](left, right)

    def visit_UnaryOp(self, node):
        operand = self.visit(node.operand)
        op_type = type(node.op)

        if op_type not in self.unary_ops:
            raise ValueError(f"Unsupported unary operator: {op_type}")

        return self.unary_ops[op_type](operand)

    def visit_IfExp(self, node):
        return self.visit(node.body if self.visit(node.test) else node.orelse)

    def visit_Compare(self, node):
        left = self.visit(node.left)
        for op, comparator in zip(node.ops, node.comparators):
            right = self.visit(comparator)
            if type(op) not in self.comparisons:
                raise ValueError(f"Unsupported comparison: {type(op)}")
            if not self.comparisons[type(op)](left, right):
                return False
            left = right
        return True

    def visit_BoolOp(self, node):
        is_and = isinstance(node.op, ast.And)
        for value in node.values:
            result = self.visit(value)
            if bool(result) != is_and:
                break
        return result

    def visit_List(self, node):
        return [self.visit(element) for element in node.elts]

    visit_Tuple = visit_List

    def visit_Call(self, node):
        if not isinstance(node.func, ast.Name):
            raise ValueError("Only simple function calls allowed")

        func_name = node.func.id
        if func_name not in self.functions:
            raise ValueError(f"Unsupported function: {func_name}")

        visit = self.visit_text if func_name == "str" else self.visit
        args = [visit(arg) for arg in node.args]
        return self.functions[func_name](*args)

    def generic_visit(self, node):
        raise ValueError(f"Unsupported expression: {type(node).__name__}")

    def visit_ListComp(self, node):
        result = []

        def recurse(level):
            if level == len(node.generators):
                result.append(self.visit(node.elt))
                return

            gen = node.generators[level]

            iterable = self.visit(gen.iter)

            for value in iterable:
                old = self.variables.get(gen.target.id, None)
                had_old = gen.target.id in self.variables

                self.variables[gen.target.id] = value

                if not gen.ifs or all(self.visit(cond) for cond in gen.ifs):
                    recurse(level + 1)

                if had_old:
                    self.variables[gen.target.id] = old
                else:
                    del self.variables[gen.target.id]

        recurse(0)

        return result

    def visit_JoinedStr(self, node):
        return "".join(str(self.visit(v)) for v in node.values)

    def visit_FormattedValue(self, node):
        return self.visit_text(node.value)   