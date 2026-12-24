"""저장소 파일끼리 가져다 쓰는 이름이 정말 있는지 — 실행하지 않고 글자만 견준다.

12/24: `scrape_fin.NAS_UA` 를 없애면서 그것을 가져다 쓰던 scrape_live_us(3분마다 도는 미국 속보)를 못 봤다.
수집기는 불러오는 순간 죽는데 `py_compile` 도 다른 검사도 이것을 못 잡는다.
"""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
DIRS = (ROOT, ROOT / "realtime")


def names(tree):
    """그 파일이 맨 바깥에서 만드는 이름들(if·try·with·for 안까지). `import *` 가 있으면 None(모른다)."""
    out, todo = set(), list(tree.body)
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(n.name)
            for g in ast.walk(n):                                # 함수 안에서 global 로 만드는 이름
                if isinstance(g, ast.Global):
                    out.update(g.names)
            continue
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            if any(a.name == "*" for a in n.names):
                return None
            out.update((a.asname or a.name).split(".")[0] for a in n.names)
            continue
        out.update(x.id for x in ast.walk(n) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store))
        for part in ("body", "orelse", "finalbody"):
            todo += getattr(n, part, [])
        for h in getattr(n, "handlers", []):
            todo += h.body
    return out


class LocalImportTest(unittest.TestCase):
    def test_names_exist(self):
        trees = {f: ast.parse(f.read_text(encoding="utf-8")) for d in DIRS for f in sorted(d.glob("*.py"))}
        have = {f: names(t) for f, t in trees.items()}
        bad, seen = [], 0
        for f, t in trees.items():
            home = [f.parent] + [d for d in DIRS if d != f.parent]     # 같은 폴더가 먼저, 서버는 맨 위 폴더도 본다
            mods = {}                                            # 이 파일에서 부르는 이름 -> 저장소 파일
            for n in ast.walk(t):
                if isinstance(n, ast.ImportFrom) and not n.level and n.module:
                    src = next((d / f"{n.module}.py" for d in home if (d / f"{n.module}.py") in have), None)
                    if src and have[src] is not None:
                        seen += len(n.names)
                        bad += [f"{f.name}:{n.lineno} {src.name} 에 {a.name} 이 없다" for a in n.names if a.name not in have[src]]
                elif isinstance(n, ast.Import):
                    for a in n.names:
                        src = next((d / f"{a.name}.py" for d in home if (d / f"{a.name}.py") in have), None)
                        if src and have[src] is not None:
                            mods[a.asname or a.name] = src
            local = {x.id for x in ast.walk(t) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)}
            local |= {a.arg for x in ast.walk(t) if isinstance(x, ast.arguments)
                      for a in x.posonlyargs + x.args + x.kwonlyargs + [y for y in (x.vararg, x.kwarg) if y]}
            for n in ast.walk(t):                                # 모듈.이름 — 같은 이름의 변수를 쓰는 파일은 건너뛴다
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and isinstance(n.ctx, ast.Load) \
                        and n.value.id in mods and n.value.id not in local:
                    seen += 1
                    src = mods[n.value.id]
                    if n.attr not in have[src] and not n.attr.startswith("__"):
                        bad.append(f"{f.name}:{n.lineno} {src.name} 에 {n.attr} 이 없다")
        self.assertGreater(seen, 300)                            # 아무것도 안 보고 통과하지 않게
        self.assertEqual([], bad)


if __name__ == "__main__":
    unittest.main()
