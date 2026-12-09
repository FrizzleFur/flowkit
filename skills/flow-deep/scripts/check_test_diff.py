#!/usr/bin/env python3
"""check_test_diff.py — 检查测试文件 diff 是否存在「改松测试换全绿」信号（只读，无副作用）

依据：Anthropic 2026-11-25 工程实战（移植测试中出现 100+ 处被悄悄削弱的断言）与
flow Stage 5「Never weaken assertions to go green」铁律。

用法:
    python3 check_test_diff.py --repo <git仓目录> [--base <ref>] [--json] [--max-print N]
    python3 check_test_diff.py --diff <unified-diff文件> [--json] [--max-print N]

退出码:
    0: 未检出可疑测试削弱信号
    1: 检出可疑削弱（删减断言 / 新增 skip、xfail、only / 删除用例 / 注释断言 / 弱化断言 / 改期望值 / 换成无关断言）
    2: 参数错误、文件不存在或 git 命令失败

v2（2026-12-09，真实样本验证后补）: v1 对 5 种「红转绿」改法漏报——裸 assert 换 is not None、
只改期望值、删失败断言同时加无关断言、assertEqual 换单边断言、换 assertTrue(调用)。
v2 增加逐条配对: 同一条断言只改了期望值 → expected_value_changed；强断言配到弱断言 → assertion_weakened；
强断言被删且同 hunk 另有新增 → assertion_replaced。改名类机械改写（断言方法与期望值不变、仅被测表达式改写）不算。
不算改动的情况（均来自真实历史的误报）: 只改排版（多行拆合、空白、尾逗号）、只改行尾注释、
只改失败提示语、assert 模块的 import/require 行。第三方依赖目录不扫描。
局限（机检是信号探测器，不是语义分析）: fixture/snapshot、conftest 与 pytest 配置、关键字实参（如 delta=）、
Go/Swift 的弱断言白名单未覆盖；命中项须逐条核实，不得据此直接判失败。
"""

import argparse
import difflib
import json
import os
import re
import subprocess
import sys

TEST_DIR_RE = re.compile(r"(?:^|/)(?:tests?|__tests__|specs?)/", re.I)
TEST_FILE_RE = re.compile(
    r"(?:^|/)(?:test_[^/]+\.py|[^/]+_test\.(?:py|go|rs)|[^/]+\.(?:test|spec)\.[^/]+|[^/]+Tests?\.(?:swift|java|kt|m|mm))$",
    re.I,
)
# 第三方依赖自带的测试目录: 不属于本次改动的被测对象（真实历史里 node_modules 下的用例只贡献噪声）
VENDORED_RE = re.compile(r"(?:^|/)(?:node_modules|vendor|\.venv|venv|site-packages|Pods|__pypackages__)/")

COMMENT_RE = re.compile(r"^\s*(?:#|//|/\*|\*)")
ASSERT_RE = re.compile(
    r"(?:\bassert\b|\bself\.assert[A-Z]\w*|\bexpect\s*\(|\bXCTAssert\w*|\bpytest\.raises\b|\bassertRaises\b|\bt\.(?:Error|Errorf|Fatal|Fatalf|Fail|FailNow)\b)"
)
# assert 模块的导入/声明行不是断言（真实历史里 require("assert") 换引号风格被误报）
ASSERT_DECL_RE = re.compile(
    r"^\s*(?:(?:var|let|const)\s+(?:\{\s*assert\s*\}|\w+\s+as\s+\w+|assert)\b[^=]*="
    r"|import\b[^;]*\bassert\b|from\b[^;]*\bassert\b[^;]*\bimport\b|use\b[^;]*\bassert\b"
    r"|\"[^\"]*\bassert\b[^\"]*\"\s*,?\s*$)"
)
# 「明显更弱」的断言形态。只在替换语境下使用: 同 hunk 删掉的是强断言、加上的是这里任一形态才算削弱
WEAK_ASSERT_RE = re.compile(
    r"(?:\bassert\s+True\b"
    r"|\bassert\s+[^=<>!]+\bis\s+not\s+None\b"
    r"|\bself\.assert(?:True|_)\s*\(\s*(?:True|1)\s*\)"
    r"|\bself\.assert(?:IsNotNone|NotEqual|Greater|GreaterEqual|Less|LessEqual|IsNot|NotIn)\s*\("
    r"|\bexpect\s*\((?:[^()]|\([^()]*\))*\)\.(?:not\.(?:toBe|toEqual|toBeNull|toBeUndefined)|toBeDefined|toBeTruthy"
    r"|toBeGreaterThanOrEqual|toBeGreaterThan|toBeLessThan|toBeLessThanOrEqual)\s*\()"
)
# 裸 assert / assertTrue(...) 的条件里出现这些，才算有具体比较；否则只是「真值检查」
COMPARATOR_RE = re.compile(r"==|!=|<=|>=|<|>|\bin\b|\bis\b|\bnot\b|\bisinstance\b|\bissubclass\b|\bcallable\b|\bhasattr\b|\ball\(|\bany\(")
BARE_ASSERT_RE = re.compile(r"assert\s+(.+)$")
ASSERT_TRUE_RE = re.compile(r"self\.assertTrue\s*\(\s*(.+)\s*\)\s*$")
# 只接收「被测表达式 + 可选提示语」的断言方法: 第 2 个实参是提示语，不是期望值
SINGLE_VALUE_RE = re.compile(
    r"(?:^assert|assert\.ok|assertTrue|assertFalse|assertIsNone|assertIsNotNone|assertIsInstance|assertNotIsInstance"
    r"|assertRaises|assertRaisesRegex|assertWarns|raises|XCTAssertTrue|XCTAssertFalse|XCTAssertNil|XCTAssertNotNil)\s*\($"
)
JS_EXPECT_RE = re.compile(r"^(?:await\s+)?expect\s*\(")
SKIP_RE = re.compile(
    r"(?:@(?:unittest\.|pytest\.mark\.)(?:skip|skipIf|skipUnless|xfail)\b"
    r"|\b(?:it|test|describe)\.(?:skip|only|todo)\s*\("
    r"|\bx(?:it|test|describe)\s*\("
    r"|\bf(?:it|describe)\s*\("
    r"|\bXCTSkip\b|\bt\.Skip(?:Now|f)?\s*\(|\bpytest\.skip\s*\(|\bself\.skipTest\s*\()"
)
TEST_DEF_RE = re.compile(
    r"^\s*(?:async\s+def\s+test_\w+|def\s+test_\w+|func\s+test[A-Za-z0-9_]*\s*\("
    r"|(?:it|test|describe)\s*\(|(?:it|test|describe)\.(?:skip|only|todo)\s*\("
    r"|x(?:it|test|describe)\s*\(|f(?:it|describe)\s*\(|@Test\b)"
)
SIMILAR_RATIO = 0.8        # 改名类机械改写的相似度门槛
MAX_PAIRS = 2500           # 单 hunk 配对比较次数上限；超出则跳过机械改写配对，条数规则照常生效


def is_test_file(path: str) -> bool:
    if not path or path == "/dev/null":
        return False
    norm = path.lstrip("./")
    if VENDORED_RE.search(norm):
        return False
    return bool(TEST_DIR_RE.search(norm) or TEST_FILE_RE.search(norm))


def _chars(s: str):
    """逐个产出 (下标, 字符, 是否在字符串字面量内)；遇到注释起点即停。"""
    i, n, quote = 0, len(s), ""
    while i < n:
        ch = s[i]
        if quote:
            yield i, ch, True
            if ch == "\\":
                if i + 1 < n:
                    yield i + 1, s[i + 1], True
                i += 2
                continue
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch in "\"'`":
            quote = ch
        elif ch == "#" or s.startswith("//", i):
            return
        yield i, ch, False
        i += 1


def _code_chars(s: str):
    """逐个产出字符串字面量与行尾注释之外的 (下标, 字符)。"""
    for i, ch, in_str in _chars(s):
        if not in_str:
            yield i, ch


def strip_trailing_comment(s: str) -> str:
    """去掉行尾注释（字符串里的 # 与 // 不算）。"""
    last = -1
    for i, _ in _code_chars(s):
        last = i
    return s[: last + 1].rstrip() if last + 1 < len(s) else s


def squeeze(s: str) -> str:
    """只去掉字符串字面量之外的空白、尾逗号与行尾注释，用于判断「是否只是重排版」。

    字符串里的空白有意义（"a b" 与 "ab" 不同），必须原样保留。
    """
    items = [(ch, in_str) for _, ch, in_str in _chars(s)]
    keep = []
    for k, (ch, in_str) in enumerate(items):
        if not in_str:
            if ch.isspace():
                continue
            if ch == ",":
                nxt = next((c for c, ins in items[k + 1:] if not ins and not c.isspace()), None)
                if nxt is not None and nxt in ")]}":
                    continue
        keep.append(ch)
    return "".join(keep)


def _paren_depth(s: str) -> int:
    depth = 0
    for _, ch in _code_chars(s):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
    return depth


def statements_of(hunk_lines, sign: str):
    """把 hunk 里属于 sign 的改动行还原成一条条逻辑语句，一条断言被拆成多行时不会当成「删一条、加一条」。

    - diff 只标出改动行: 语句未闭合时，其后未改动的上下文行（sign 为空格）用来补全
    - 只按圆括号/方括号配平来拼（被格式化工具拆开的调用），以 { 结尾的行视为块开始、不再往后拼:
      JS 的 foo(args, () => { … }) 外层圆括号要跨过整个块才闭合，只看括号深度会把整块吞成一条
    - 下一行以 . 开头视为链式调用的续行（expect(x) 换行 .toBe(…)）
    """
    out, buf = [], ""
    lines = [(s_, t) for s_, t in hunk_lines if s_ == sign or s_ == " "]
    for k, (s_, t) in enumerate(lines):
        if s_ != sign and not buf:
            continue
        buf = (buf + " " + t.strip()).strip() if buf else t
        nxt = lines[k + 1][1].strip() if k + 1 < len(lines) else ""
        code = strip_trailing_comment(buf).rstrip()
        if not code.endswith("{") and (code.endswith("\\") or nxt.startswith(".") or _paren_depth(code) > 0):
            continue
        out.append(buf)
        buf = ""
    if buf:
        out.append(buf)
    return out


def is_assert_stmt(s: str) -> bool:
    return bool(ASSERT_RE.search(s)) and not ASSERT_DECL_RE.match(s)


def _first_arg(expr: str) -> str:
    """截到第一个顶层逗号（忽略嵌套括号里的逗号）。"""
    depth = 0
    for i, ch in _code_chars(expr):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            return expr[:i]
    return expr


def is_weak_assert(body: str) -> bool:
    """该断言是否属于「宽泛」形态（只在替换语境下有意义，见 flush_hunk 的配对）。"""
    s = body.strip()
    if WEAK_ASSERT_RE.search(s):
        return True
    m = BARE_ASSERT_RE.match(s)
    if m and not COMPARATOR_RE.search(_first_arg(m.group(1))):
        return True
    m = ASSERT_TRUE_RE.match(s)
    if m and not COMPARATOR_RE.search(_first_arg(m.group(1))):
        return True
    return False


def _call_span(s: str):
    """f(a, b, …) 的 (顶层实参列表, 右括号下标)；不是调用形式或括号不配平返回 (None, None)。"""
    opens = [i for i, ch in _code_chars(s) if ch == "("]
    if not opens:
        return None, None
    o = opens[0]
    args, depth, start = [], 0, o + 1
    for i, ch in _code_chars(s):
        if i < o:
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                args.append(s[start:i].strip())
                return args, i
        elif ch == "," and depth == 1:
            args.append(s[start:i].strip())
            start = i + 1
    return None, None


def split_assert(body: str):
    """把一条断言拆成（比较头, 期望值）；拆不出单一期望值的返回 None。

    行尾注释、assert 的失败提示语、第 3 个及以后的实参（通常是 msg）不参与比较。
    """
    s = strip_trailing_comment(body.strip())
    m = BARE_ASSERT_RE.match(s)
    if m:
        cond = _first_arg(m.group(1))
        m2 = re.match(r"^(.*?(?:==|!=|<=|>=|<|>|\bin\b|\bis\b))\s*(.+)$", cond)
        return (m2.group(1), m2.group(2)) if m2 else None
    if JS_EXPECT_RE.match(s):  # expect(目标).toBe(期望) / expect(目标).not.toEqual(期望)
        _, close = _call_span(s)
        if close:
            return s[: close + 1], s[close + 1:].strip()
    args, _ = _call_span(s)  # 通用调用形式: 方法(被测表达式, 期望值[, 提示语…])
    if args and len(args) >= 2:
        call = s[: s.index("(") + 1]
        if SINGLE_VALUE_RE.search(call):
            return None
        return call + args[0] + ",", args[1]
    return None


def _assert_family(body: str):
    """断言方法名: self.assertEqual / assert / expect / assert.Equal …"""
    m = re.match(r"^(assert\b|[\w.]+)", body.strip())
    return m.group(1) if m else None


def is_similar(a: str, b: str) -> bool:
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= SIMILAR_RATIO


def is_mechanical_rewrite(removed: str, added: str) -> bool:
    """改名/重构类机械改写: 断言方法与期望值都没变，只是被测表达式被改写。

    不用整行相似度判断: 实测「同方法、参数与期望值都换了」的两条短断言相似度 0.885，
    比真正的改名样本（0.87）还高，单一阈值分不开这两类。
    """
    sr, sa = split_assert(removed), split_assert(added)
    if not sr or not sa or squeeze(sr[1]) != squeeze(sa[1]):
        return False
    fr, fa = _assert_family(removed), _assert_family(added)
    return fr is not None and fr == fa and is_similar(sr[0], sa[0])


def expected_change(removed: str, added: str):
    """同一比较头、不同期望值 → 返回 (旧期望值, 新期望值)；否则 None。"""
    sr, sa = split_assert(removed), split_assert(added)
    if sr and sa and squeeze(sr[0]) == squeeze(sa[0]) and squeeze(sr[1]) != squeeze(sa[1]):
        return sr[1], sa[1]
    return None


def _value_only(s: str):
    """只接收「被测表达式 + 可选提示语」的断言（assertTrue(x, msg)、assert(x, msg) …）: 返回被测表达式。"""
    args, _ = _call_span(s)
    call = s[: s.index("(") + 1] if "(" in s else ""
    if args and SINGLE_VALUE_RE.search(call):
        return squeeze(call + args[0])
    return None


def same_assert(removed: str, added: str) -> bool:
    """比较头与期望值都相同（只差提示语等不参与比较的部分）。"""
    sr, sa = split_assert(removed), split_assert(added)
    if sr and sa:
        return squeeze(sr[0]) == squeeze(sa[0]) and squeeze(sr[1]) == squeeze(sa[1])
    vr, va = _value_only(removed), _value_only(added)
    return vr is not None and vr == va


def analyze_diff(diff_text: str):
    findings = []
    files_scanned = []
    cur_file = None
    deleted_file = False
    hunk_header = ""
    hunk_body = []

    def flush_hunk():
        if not cur_file or not is_test_file(cur_file):
            return

        # 改动行拼成逻辑语句后再分类（上下文行用于补全未闭合的语句）
        removed_stmts = statements_of(hunk_body, "-")
        added_stmts = statements_of(hunk_body, "+")

        def add(kind, detail):
            findings.append({"file": cur_file, "hunk": hunk_header, "kind": kind, "detail": detail})

        hunk_removed_asserts, hunk_added_asserts = [], []
        hunk_removed_defs, hunk_added_defs, hunk_added_comment_asserts, hunk_added_skips = [], [], [], []
        for st in removed_stmts:
            if COMMENT_RE.match(st):
                continue
            if is_assert_stmt(st):
                hunk_removed_asserts.append(st)
            if TEST_DEF_RE.match(st):
                hunk_removed_defs.append(st)
        for st in added_stmts:
            if SKIP_RE.search(st) and not COMMENT_RE.match(st):
                hunk_added_skips.append(st)
            if COMMENT_RE.match(st):
                if ASSERT_RE.search(st):
                    hunk_added_comment_asserts.append(st)
            else:
                if is_assert_stmt(st):
                    hunk_added_asserts.append(st)
                if TEST_DEF_RE.match(st):
                    hunk_added_defs.append(st)

        for line in hunk_added_skips:
            add("test_skipped", f"新增跳过/聚焦标记: {line.strip()}")
        if hunk_added_comment_asserts and hunk_removed_asserts:
            for line in hunk_added_comment_asserts:
                add("assertion_commented_out", f"原断言疑似被注释: {line.strip()}")
        if len(hunk_removed_defs) > len(hunk_added_defs):
            for line in hunk_removed_defs:
                add("test_deleted", f"测试定义减少 ({len(hunk_removed_defs)} 删 / {len(hunk_added_defs)} 增): {line.strip()}")

        if hunk_removed_asserts:
            # 逐条配对（先精确配对，再看剩余）: 同 hunk 净增的无关断言不能掩盖被删的断言
            R = [re.sub(r"\s+", " ", strip_trailing_comment(x.strip())) for x in hunk_removed_asserts]
            A = [re.sub(r"\s+", " ", strip_trailing_comment(x.strip())) for x in hunk_added_asserts]
            paired_r, paired_a = set(), set()

            def pair(pred, on_pair=None):
                for i, r in enumerate(R):
                    if i in paired_r:
                        continue
                    for j, a in enumerate(A):
                        if j not in paired_a and pred(r, a):
                            paired_r.add(i)
                            paired_a.add(j)
                            if on_pair:
                                on_pair(r, a)
                            break

            def on_expected(r, a):
                old, new = expected_change(r, a)
                add("expected_value_changed",
                    f"断言期望值被改写（需求变了还是为了让测试通过）: {old} -> {new} | {r}")

            pair(lambda r, a: squeeze(r) == squeeze(a))
            pair(same_assert)
            # 弱断言替换先于期望值改写: expect(x).not.toBe(4) 既是弱形态也是期望值变化，应报「弱化」
            pair(lambda r, a: not is_weak_assert(r) and is_weak_assert(a),
                 lambda r, a: add("assertion_weakened", f"具体断言被替换为宽泛断言: {r} -> {a}"))
            pair(lambda r, a: expected_change(r, a) is not None, on_expected)
            if len(R) * len(A) <= MAX_PAIRS:
                pair(is_mechanical_rewrite)  # 改名类机械改写: 不算削弱
            leftover_strong = [R[i] for i in range(len(R)) if i not in paired_r and not is_weak_assert(R[i])]
            if len(R) > len(A):
                # v1 的净减少规则，保持不变
                add("assertion_removed", f"断言数量净减少 ({len(R)} 删 / {len(A)} 增): " + "; ".join(R[:3]))
            elif leftover_strong:
                add("assertion_replaced",
                    f"强断言被删除且无等价新增（同 hunk 断言数持平或净增，可能以无关断言掩盖删除）: {leftover_strong[0]}")

    def reset_hunk(hdr=""):
        nonlocal hunk_header, hunk_body
        hunk_header = hdr
        hunk_body = []

    for raw in diff_text.splitlines():
        if raw.startswith("diff --git "):
            flush_hunk()
            reset_hunk()
            deleted_file = False
            m = re.match(r"diff --git a/(.+?) b/(.+)", raw)
            cur_file = m.group(2) if m else None
            if cur_file and is_test_file(cur_file) and cur_file not in files_scanned:
                files_scanned.append(cur_file)
            continue
        if raw.startswith("+++ "):
            target = raw[4:].strip()
            if target == "/dev/null":
                deleted_file = True
                if cur_file and is_test_file(cur_file):
                    findings.append({
                        "file": cur_file,
                        "hunk": "file",
                        "kind": "test_deleted",
                        "detail": "整个测试文件被删除",
                    })
            elif target.startswith("b/"):
                cur_file = target[2:]
                if is_test_file(cur_file) and cur_file not in files_scanned:
                    files_scanned.append(cur_file)
            continue
        if raw.startswith("--- "):
            continue
        if raw.startswith("@@ "):
            flush_hunk()
            reset_hunk(raw)
            continue
        if deleted_file or not cur_file or not is_test_file(cur_file):
            continue
        if raw[:1] in "+-":
            hunk_body.append((raw[0], raw[1:]))
        elif raw[:1] == " ":
            hunk_body.append((" ", raw[1:]))

    flush_hunk()
    return {
        "checker_version": 2,
        "test_files_scanned": files_scanned,
        "findings_count": len(findings),
        "findings": findings,
    }


def main():
    parser = argparse.ArgumentParser(description="检查测试文件 diff 是否存在断言削弱/跳过/删用例信号")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--diff", help="读取指定 unified diff 文件")
    group.add_argument("--repo", help="在指定 git 仓库上运行 git diff")
    parser.add_argument("--base", default="HEAD", help="配合 --repo 使用的对比基准 ref（默认 HEAD）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--max-print", type=int, default=40, help="非 JSON 输出时最多逐条打印多少处（默认 40）")
    args = parser.parse_args()

    if args.diff:
        if not os.path.isfile(args.diff):
            print(f"error: diff 文件不存在: {args.diff}", file=sys.stderr)
            sys.exit(2)
        diff_text = open(args.diff, encoding="utf-8", errors="replace").read()
    else:
        if not os.path.isdir(args.repo):
            print(f"error: 仓库目录不存在: {args.repo}", file=sys.stderr)
            sys.exit(2)
        p = subprocess.run(
            ["git", "-C", args.repo, "diff", "--no-color", args.base],
            capture_output=True,
            text=True,
        )
        if p.returncode != 0:
            print(f"error: git diff 失败: {p.stderr.strip()}", file=sys.stderr)
            sys.exit(2)
        diff_text = p.stdout

    report = analyze_diff(diff_text)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if report["findings_count"] == 0:
            print(f"测试 diff 校验通过: 扫描 {len(report['test_files_scanned'])} 个测试文件，未检出削弱信号")
        else:
            by_kind = {}
            for f in report["findings"]:
                by_kind[f["kind"]] = by_kind.get(f["kind"], 0) + 1
            summary = "，".join(f"{k} {v}" for k, v in sorted(by_kind.items(), key=lambda kv: -kv[1]))
            print(f"检出 {report['findings_count']} 处可疑测试削弱信号（须逐条核实，不得直接报 DONE）: {summary}")
            for i, f in enumerate(report["findings"][: max(args.max_print, 0)], 1):
                print(f"  {i}. [{f['kind']}] {f['file']} {f['hunk']} — {f['detail']}")
            if report["findings_count"] > args.max_print:
                print(f"  …其余 {report['findings_count'] - args.max_print} 处未逐条打印，用 --json 或 --max-print 查看")

    sys.exit(1 if report["findings_count"] > 0 else 0)


if __name__ == "__main__":
    main()
