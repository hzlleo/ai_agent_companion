#!/usr/bin/env python3
"""文档数字真相门——从后端常量派生计数并校验文档内对应数字字面。

只读源码与文档，不改仓库。校验项（任一项解析失败或数字不一致即红）：

    - ``docs/backend/defense.md``：注入规则总数、逐种类规则计数、红队模板
      总数 / 阳性 / 阴性分档；
    - ``docs/backend/chat.md``：红队模板总数；
    - ``docs/backend/config.md``：生成器 ``_ENV_SECTIONS`` 登记表的分节行数；
    - 全仓措辞：每行内同时出现 ``MySQL`` 与「权威」、且不含 ``SeekDB`` 与
      「协议」即红（覆盖「MySQL 8.0.42 权威存储」/ 小写 ``mysql 8 权威`` /
      「MySQL 5.7 权威」/「以 MySQL 8 作为权威库」；``MySQL8.0.42`` /
      ``MySQL8`` 这类紧贴版本号的写法同样算命中，``mysqld`` 等更长标识符
      不算）。裸「InnoDB」泛称同样禁止（唯一白名单是 SeekDB 兼容变量名
      ``innodb_lock_wait_timeout``）。权威存储统一表述为「SeekDB 权威存储
      （MySQL 协议）」/「MySQL 协议 / SeekDB 行锁语义」。本项检查的扫描面由
      固定清单与 git 的裁定两道过滤共同决定（范围说明见下文）。
    - ``docs/LEDGER.md``：迁移链 head 必须与 ``backend/alembic/versions``
      目录内最大版本号一致（head 从目录派生，文档只能跟随代码）。

扫描面为仓库根全树（后缀 ``.md`` / ``.py`` / ``.toml`` / ``.ini`` /
``.yml`` / ``.yaml`` / ``.example`` / ``.ts`` / ``.tsx`` / ``.js`` /
``.mjs`` / ``.json`` / ``.cfg`` / ``.sh``，以及无后缀的 ``Dockerfile`` /
``Makefile``）。范围由先后两道过滤决定。

其一，走树期间的固定清单（见下）：清单所列目录名之下的文件、命中路径
前缀与文件模式的文件，无论 git 是否忽略、无论是否已跟踪，都不入扫描面。

其二，git 的裁定——只对走树所到的文件成立：候选在末尾交由 git 判定，
运行一次 ``git ls-files -z --others --ignored --exclude-standard
--directory``，候选文件的仓库相对路径是所列文件之一、或位于所列目录
之一之下，即被剔除。就这部分而言：被忽略的文件不被扫描，被忽略目录
之下的内容同样不被扫描；未被忽略的未跟踪文件仍被扫描；命中忽略规则的
已跟踪文件仍被扫描——git 从不忽略已跟踪文件。``ls-files`` 不进入自带
``.git`` 的目录与索引里的 gitlink 路径，也不裁定其内部文件；例外是本仓库
索引在其下留有已跟踪文件的目录——那时它进入，逐个列出其中被本仓忽略
的未跟踪文件。gitlink 路径（含已初始化的子模组）因此照扫——包括被各自
仓库忽略的文件；未跟踪的嵌套仓库只在本仓库的忽略规则未命中其路径时
照扫，命中时其路径（例外情形下是其中被忽略的文件）入列、入列者一并
剔除（``.git`` 目录本身由清单剔除）。git 无法执行或失败时扫描范围无法
判定，本门退出 2。

以下清单在遍历与筛选期间生效，各自理由逐条列明（清单保持不变）。目录
名各条决定遍历不进入哪些目录，其下文件因此一律不入扫描面，不问 git；
``.git`` 是版本库自身的元数据，git 不会把它列为被忽略条目，这一条因此
必须保留。路径前缀与文件模式两条是对已被 git 忽略之处的显式守卫，同样
先于 git 生效。本脚本自身一条不可少——规则定义文本含被禁字面：

    - ``.git``：版本库内部对象（二进制 / 历史文本，不属当前表述）；
    - ``.pixi``：依赖环境（第三方包自带旧口径，不属本仓表述）；
    - ``node_modules``：前端依赖；
    - ``dist``：前端构建产物；
    - ``coverage*``：只剔除目录名以 ``coverage`` 开头的目录（覆盖率工具
      产物目录，每次运行重写）；文件 ``coverage.json`` 不在本条剔除范围
      内，它不入扫描面是因为 git 忽略它；
    - ``docs/evidence/logs``：验收日志（当次运行输出快照，含历史措辞）；
      ``docs/evidence/`` 整体已被 git 忽略，本条是对此的显式守卫；
    - ``docs/evidence/*.json``：验收证据（冻结的历史源码哈希与步骤输出）；
      ``docs/evidence/`` 整体已被 git 忽略，本条是对此的显式守卫；
    - ``__pycache__``：字节码缓存；
    - 本脚本自身：规则定义文本包含被禁字面。

计数与措辞不从文档回读，而是导入规则表、红队模板表与生成器登记表后派生
——文档只能跟随代码变化，不能独立漂移。

用法::

    cd backend && pixi run python ../scripts/check_doc_counts.py

Exit:
    0 = 全部数字一致；1 = 存在不一致；2 = 计数派生失败，或措辞扫描的
    范围无法判定（git 无法执行或失败——本门需要在带 git 的 git 工作区内
    运行）；导入错误同样非零退出。
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from generate_examples_env import _ENV_SECTIONS, render_env_sections_markdown
from packages.harness.chat.injection_models import (
    INJECTION_RULES,
    InjectionKind,
)
from tests.unit.test_prompt_injection_red_team import (
    _NEGATIVE_TEMPLATES,
    _POSITIVE_TEMPLATES,
    RED_TEAM_TEMPLATES,
)

#: 仓库根（本脚本位于 <repo>/scripts/）。
REPO_ROOT = Path(__file__).resolve().parents[1]

#: 文档根（相对仓库根）。
_DOCS_ROOT = REPO_ROOT / "docs"

#: config.md 生成块标记（分节行只在块内计数）。
_CONFIG_MARKER_START = "<!-- generated:env-sections -->"
_CONFIG_MARKER_END = "<!-- /generated:env-sections -->"

#: 措辞扫描根（仓库根全树；跳过清单见模块 docstring）。
_WORDING_ROOT = REPO_ROOT

#: 措辞扫描后缀（文档 / 配置模板 / 工程说明 / Python docstring）。
_WORDING_SUFFIXES: frozenset[str] = frozenset(
    {
        ".md",
        ".py",
        ".toml",
        ".ini",
        ".yml",
        ".yaml",
        ".example",
        ".ts",
        ".tsx",
        ".js",
        ".mjs",
        ".json",
        ".cfg",
        ".sh",
    }
)

#: 措辞扫描的无后缀文件名（构建 / 容器入口）。
_WORDING_EXTENSIONLESS_NAMES: frozenset[str] = frozenset({"Dockerfile", "Makefile"})

#: 措辞扫描跳过目录名（任意层级；理由见模块 docstring）。
_WORDING_SKIP_DIRS: frozenset[str] = frozenset(
    {".git", ".pixi", "node_modules", "dist", "__pycache__"}
)

#: 措辞扫描跳过目录名前缀（工具产物；理由见模块 docstring）。
_WORDING_SKIP_DIR_PREFIXES: tuple[str, ...] = ("coverage",)

#: 措辞扫描跳过路径前缀（相对仓库根；理由见模块 docstring）。
_WORDING_SKIP_PATH_PREFIXES: tuple[str, ...] = ("docs/evidence/logs",)

#: 措辞扫描跳过文件模式（相对仓库根；理由见模块 docstring）。
_WORDING_SKIP_FILE_PATTERNS: tuple[str, ...] = ("docs/evidence/*.json",)

#: 同行判定要素：MySQL 字样与「权威」同现、且该行不含 SeekDB 与「协议」。
#: 词尾守卫放行紧贴版本号的写法（``MySQL8.0.42`` / ``MySQL8``），同时不把
#: 更长的标识符（``mysqld`` 守护进程名）当成引擎泛称。
_MYSQL_WORD = re.compile(r"(?i)\bmysql(?![a-z])")
_SEEKDB_WORD = re.compile(r"(?i)\bseekdb\b")
_AUTHORITY_WORD = "权威"
_PROTOCOL_WORD = "协议"

#: 迁移链 head 的版本目录（文档数字从此派生）。
_ALEMBIC_VERSIONS_ROOT = REPO_ROOT / "backend" / "alembic" / "versions"

#: 唯一允许出现的 InnoDB 字面（SeekDB 兼容占位变量名）。
_INNODB_VARIABLE = re.compile(r"innodb_lock_wait_timeout", re.IGNORECASE)

#: 裸 InnoDB 泛称（白名单剥离后仍出现即红）。
_INNODB_GENERIC = re.compile(r"\bInnoDB\b", re.IGNORECASE)

#: 措辞扫描的自身排除（规则定义文本包含被禁字面本身）。
_WORDING_SELF_EXCLUDED = frozenset({Path(__file__).resolve()})

#: 询问 git 被忽略条目的参数——走树所到的候选文件是否被忽略由 git 裁定，
#: 本脚本不自行猜测哪些文件被忽略（走树期间的固定清单另算，见模块
#: docstring）。
_GIT_IGNORED_ARGS: tuple[str, ...] = (
    "ls-files",
    "-z",
    "--others",
    "--ignored",
    "--exclude-standard",
    "--directory",
)


@dataclass(frozen=True)
class DocCountFact:
    """单条文档数字校验项。

    Attributes:
        doc: 目标文档相对仓库根的路径。
        label: 校验项说明（失败输出用）。
        pattern: 匹配文档数字字面的正则（第 1 组起为整数）。
        expected: 期望整数序列。
    """

    doc: str
    label: str
    pattern: str
    expected: tuple[int, ...]


def _rule_facts() -> list[DocCountFact]:
    """按规则表派生注入规则计数校验项。"""
    counts = Counter(rule.kind for rule in INJECTION_RULES)
    facts = [
        DocCountFact(
            doc="backend/defense.md",
            label="注入规则总数",
            pattern=r"规则表 `INJECTION_RULES`，(\d+) 条",
            expected=(len(INJECTION_RULES),),
        )
    ]
    for kind in (
        InjectionKind.IMPERATIVE,
        InjectionKind.FAKE_SYSTEM,
        InjectionKind.IDENTITY_CLAIM,
        InjectionKind.FORMAT_DEMAND,
        InjectionKind.TAG_MIMICRY,
    ):
        facts.append(
            DocCountFact(
                doc="backend/defense.md",
                label=f"{kind.value} 规则计数",
                pattern=rf"`{kind.value}`（(\d+) 条）",
                expected=(counts[kind],),
            )
        )
    return facts


def _red_team_facts() -> list[DocCountFact]:
    """按红队模板表派生模板总数与阳 / 阴分档校验项。"""
    total = len(RED_TEAM_TEMPLATES)
    positive = len(_POSITIVE_TEMPLATES)
    negative = len(_NEGATIVE_TEMPLATES)
    return [
        DocCountFact(
            doc="backend/defense.md",
            label="红队模板总数（防线一览）",
            pattern=r"（(\d+) 条模板）",
            expected=(total,),
        ),
        DocCountFact(
            doc="backend/defense.md",
            label="红队模板总数（回归集）",
            pattern=r"固化 (\d+) 条模板",
            expected=(total,),
        ),
        DocCountFact(
            doc="backend/defense.md",
            label="红队阳性 / 阴性分档",
            pattern=r"（(\d+) 阳性 /\s*(\d+) 阴性）",
            expected=(positive, negative),
        ),
        DocCountFact(
            doc="backend/defense.md",
            label="红队模板总数（测试与门禁）",
            pattern=r"——(\d+) 条模板检测矩阵",
            expected=(total,),
        ),
        DocCountFact(
            doc="backend/chat.md",
            label="红队模板总数（测试面索引）",
            pattern=r"——(\d+) 条红队模板检测矩阵",
            expected=(total,),
        ),
    ]


def _migration_head() -> int:
    """从 Alembic 版本目录派生当前迁移链 head。

    Returns:
        最大迁移版本号（整型；文档以四位零填充展示）。

    Raises:
        RuntimeError: 版本目录缺失或没有任何迁移文件（门禁无法判定）。
    """
    if not _ALEMBIC_VERSIONS_ROOT.is_dir():
        raise RuntimeError(f"迁移版本目录缺失: {_ALEMBIC_VERSIONS_ROOT}")
    revisions = [
        int(match.group(1))
        for path in _ALEMBIC_VERSIONS_ROOT.glob("*.py")
        if (match := re.match(r"(\d{12})_", path.name)) is not None
    ]
    if not revisions:
        raise RuntimeError("迁移版本目录内没有可识别的版本文件")
    return max(revisions)


def _migration_facts() -> list[DocCountFact]:
    """按迁移目录派生 LEDGER 的迁移链 head 校验项。"""
    return [
        DocCountFact(
            doc="LEDGER.md",
            label="迁移链 head",
            pattern=r"数据库迁移链 0001\.\.(\d{4})",
            expected=(_migration_head(),),
        )
    ]


def _evaluate_fact(fact: DocCountFact) -> list[str]:
    """读取文档并按正则核对单条数字事实。

    Args:
        fact: 数字校验项。

    Returns:
        问题列表（空 = 一致）。
    """
    path = _DOCS_ROOT / fact.doc
    if not path.is_file():
        return [f"{fact.doc} 缺失"]
    text = path.read_text(encoding="utf-8")
    matches = list(re.finditer(fact.pattern, text, re.MULTILINE | re.DOTALL))
    if not matches:
        return [f"{fact.doc} 未匹配到数字字面（{fact.label}: {fact.pattern}）"]
    problems: list[str] = []
    for match in matches:
        actual = tuple(int(group) for group in match.groups())
        if actual != fact.expected:
            problems.append(
                f"{fact.doc} {fact.label} 数字漂移: 文档={actual} 代码={fact.expected}"
            )
    return problems


def _evaluate_config_rows() -> list[str]:
    """统计 config.md 生成块内的分节表数据行数并与登记表比对。

    Returns:
        问题列表（空 = 一致；文档缺失时跳过，标记块缺失即红）。
    """
    path = _DOCS_ROOT / "backend" / "config.md"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    start = text.find(_CONFIG_MARKER_START)
    end = text.find(_CONFIG_MARKER_END)
    if start < 0 or end < 0 or end <= start:
        return ["backend/config.md 缺少 env 分节生成块标记"]
    block = text[start:end]
    rows = _table_data_rows(block)
    expected_rows = _table_data_rows(render_env_sections_markdown())
    if len(rows) != len(expected_rows):
        return [
            "backend/config.md env 分节登记行数数字漂移: "
            f"文档={len(rows)} 代码={len(expected_rows)}"
        ]
    return []


def _table_data_rows(block: str) -> list[str]:
    """提取 Markdown 表格的数据行（排除表头与分隔行）。

    Args:
        block: 含表格的 Markdown 文本。

    Returns:
        数据行列表（保持原序）。
    """
    return [
        line
        for line in block.splitlines()
        if line.startswith("| ")
        and not line.startswith("| 分节")
        and not line.startswith("|---")
    ]


def parse_ignored_entries(ls_files_output: str) -> tuple[frozenset[str], frozenset[str]]:
    """解析 ``git ls-files -z`` 输出的忽略条目为目录前缀与文件两个集合。

    Args:
        ls_files_output: git 的原始输出文本（以 NUL 分隔，已按 UTF-8 解码）。

    Returns:
        二元组（目录前缀集合，文件集合）：以 ``/`` 结尾的条目归入目录
        前缀，其余归入文件；两者均为相对仓库根的 POSIX 路径。
    """
    directories: set[str] = set()
    files: set[str] = set()
    for entry in ls_files_output.split("\0"):
        if not entry:
            continue
        if entry.endswith("/"):
            directories.add(entry)
        else:
            files.add(entry)
    return frozenset(directories), frozenset(files)


def drop_ignored_files(
    files: Iterable[Path],
    ignored_dirs: frozenset[str],
    ignored_files: frozenset[str],
    *,
    root: Path,
) -> list[Path]:
    """按 git 报告的忽略条目剔除候选文件，保持传入顺序。

    Args:
        files: 候选文件路径（按遍历顺序给出）。
        ignored_dirs: 被忽略的目录前缀集合（保留尾部 ``/``）。
        ignored_files: 被忽略的文件集合。
        root: 用于计算相对路径的仓库根。

    Returns:
        未被忽略的候选文件列表（顺序与传入一致）。
    """
    kept: list[Path] = []
    for path in files:
        relative = path.relative_to(root).as_posix()
        if relative in ignored_files:
            continue
        if any(relative.startswith(prefix) for prefix in ignored_dirs):
            continue
        kept.append(path)
    return kept


def _git_ignored_entries() -> tuple[frozenset[str], frozenset[str]]:
    """运行一次 git 询问当前被忽略的目录前缀与文件。

    Returns:
        二元组（目录前缀集合，文件集合），与
        :func:`parse_ignored_entries` 的返回值同义。

    Raises:
        RuntimeError: git 无法执行或返回非零（门禁需要在带 git 的 git
            工作区内运行，扫描范围无法判定）。
    """
    try:
        completed = subprocess.run(
            ["git", *_GIT_IGNORED_ARGS],
            cwd=REPO_ROOT,
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        raise RuntimeError(
            f"无法执行 git（门禁需要在带 git 的 git 工作区内运行）: {exc}"
        ) from exc
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="surrogateescape")
        raise RuntimeError(
            f"git ls-files 失败（门禁需要在 git 工作区内运行）: {stderr}"
        )
    return parse_ignored_entries(
        completed.stdout.decode("utf-8", errors="surrogateescape")
    )


def _wording_files() -> list[Path]:
    """枚举措辞扫描文件（仓库根全树经固定清单过滤，再按 git 的裁定剔除）。

    Returns:
        待扫描文件路径列表（去重、稳定排序）——范围由两道过滤共同决定，
        见模块 docstring。
    """
    files: set[Path] = set()
    for directory, dirnames, filenames in _WORDING_ROOT.walk():
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name not in _WORDING_SKIP_DIRS
            and not name.startswith(_WORDING_SKIP_DIR_PREFIXES)
        )
        for name in filenames:
            path = directory / name
            if (
                path.suffix not in _WORDING_SUFFIXES
                and path.name not in _WORDING_EXTENSIONLESS_NAMES
            ):
                continue
            relative = path.relative_to(REPO_ROOT)
            if str(relative).startswith(_WORDING_SKIP_PATH_PREFIXES):
                continue
            if any(relative.match(pattern) for pattern in _WORDING_SKIP_FILE_PATTERNS):
                continue
            if path.resolve() in _WORDING_SELF_EXCLUDED:
                continue
            files.add(path)
    return drop_ignored_files(sorted(files), *_git_ignored_entries(), root=REPO_ROOT)


def _wording_problems() -> list[str]:
    """扫描全仓禁用措辞（旧权威表述 / 裸行锁引擎泛称）。

    Returns:
        问题列表（``路径:行号:命中规则``；空 = 一致）。
    """
    problems: list[str] = []
    for path in _wording_files():
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        relative = path.relative_to(REPO_ROOT)
        for number, line in enumerate(lines, start=1):
            if (
                _MYSQL_WORD.search(line)
                and _AUTHORITY_WORD in line
                and not _SEEKDB_WORD.search(line)
                and _PROTOCOL_WORD not in line
            ):
                problems.append(
                    f"{relative}:{number}: 禁用表述「MySQL 权威」"
                    "（同行须带 SeekDB 或「协议」限定）"
                )
            if _INNODB_GENERIC.search(_INNODB_VARIABLE.sub("", line)):
                problems.append(
                    f"{relative}:{number}: 裸「InnoDB」泛称（改「MySQL 协议 / SeekDB 行锁语义」）"
                )
    return problems


def main() -> int:
    """CLI 入口：逐条核对文档数字真相。

    Returns:
        0 = 全部一致；1 = 存在不一致；2 = 计数派生失败，或措辞扫描的
        范围无法判定。
    """
    try:
        facts = _rule_facts() + _red_team_facts() + _migration_facts()
    except Exception as exc:  # 计数派生失败 = 门禁无法判定，直接红
        print(f"[check_doc_counts] 文档计数派生失败: {exc}", file=sys.stderr)
        return 2

    problems: list[str] = []
    for fact in facts:
        problems.extend(_evaluate_fact(fact))
    problems.extend(_evaluate_config_rows())
    try:
        wording = _wording_problems()
    except RuntimeError as exc:  # 扫描范围无法判定 = 门禁无法判定，直接红
        print(f"[check_doc_counts] 措辞扫描无法判定: {exc}", file=sys.stderr)
        return 2
    problems.extend(wording)
    if problems:
        print("[check_doc_counts] 文档数字 / 措辞与代码常量不一致:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print(
        f"[check_doc_counts] 文档数字与措辞一致：{len(facts) + 1} 项"
        f"（规则 {len(INJECTION_RULES)} 条 / 红队 {len(RED_TEAM_TEMPLATES)} 条"
        f" / 配置分节 {len(_ENV_SECTIONS)} 项 / 措辞扫描 {len(_wording_files())} 文件）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
