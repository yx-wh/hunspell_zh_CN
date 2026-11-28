#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""小篆（Seal）↔ 今文字 的生成逻辑（zh_SEAL 共用）。

数据分层（越往下越不稳定，框架只依赖接口，不依赖内容）：

  1. 篆 → 隸定
     OpenCC `SealCharacters.txt`，来自 UCD `SealSources.txt` 的
     `kSEAL_MCJK`（Unicode 18.0）。这块最稳定：小篆区一码一字，
     每字恰好一个隸定目标。
  2. 现代标准字 → 隸定
     OpenCC `SealVariants.txt`（人工审过，随 OpenCC 版本增长）。
     当前约 1,080 条，覆盖不全；`參→曑`、`乘→𣔕`、`賣→𧶠` 等桥
     不在里面，所以 t2seal/seal2t 会漏转或只回到隸定。
  3. 额外桥
     本仓库的 `seal_bridge.json`（`--bridge-mode extended` 才读）。
     它是补丁，不是核心：OpenCC 后续补全后可以整份删掉。
  4. 简繁
     OpenCC `TSCharacters.txt`，逐字繁 → 简（不做词组消歧）。
  5. 日本新字体
     `jp_shinjitai.json` 的 `chars` 段（1:1 新字体 → 旧字体），
     只写「新字体 → 小篆」单向。

生成约定（与 `zh_CN.dic` 一致）：

  - 条目形态 `head st:target`；同 head 多目标每行加未定义的 `/Xx`
    （`HOMONYM_FLAG`），绕过 hunspell 1.7.3–1.7.6 的去重 bug。
  - `st:` 不追链：Hunspell 的 `stem()` 只取本条目的目标，所以这里
    直接写传递闭包（`篆 st:年`，而不是 `篆 st:秊` + `秊 st:年`）。
  - 现代 head 同时给简/繁两侧；词悦不跨源递归。
  - 生成是幂等的：每次从源表重建，不做增量修改。

已知边界：

  - 只做字符级。词级 delta（照顾不吃逐字组合的读取器）留接口，
    暂不生成；`--words` 见 TODO。
  - 没有篆形的现代字直接跳过，不发明映射。
  - 小篆全部在 U+3D000..U+3FC3F（非 BMP）；hunspell 库 API 可用，
    CLI 不能用来验证（见 README「验证」一节）。
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
HOMONYM_FLAG = "Xx"
DEFAULT_OPENCC_DATA = os.path.join(HERE, os.pardir, "OpenCC", "data", "dictionary")
DEFAULT_BRIDGE = os.path.join(HERE, "seal_bridge.json")
DEFAULT_JP = os.path.join(HERE, "jp_shinjitai.json")
DEFAULT_MAP = os.path.join(HERE, "seal_map.json")


def read_dict(path):
    """读 OpenCC 词典。

    返回 (entries, reverse_prefer)：

      entries:        key -> [value, ...]
      reverse_prefer: key -> preferred value（来自 `# @reverse-prefer:`）

    `@reverse-prefer` 的语义与 OpenCC `data/scripts/common.py` 的
    `Dict.swap()` 一致：第一个字段是「反向后的 key」，第二个是「反向
    后的首选 value」。
    """
    entries = {}
    prefer = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line:
                continue
            if line.startswith("#"):
                prefix = "# @reverse-prefer:"
                if line.startswith(prefix):
                    fields = line[len(prefix):].split()
                    if len(fields) == 2:
                        prefer[fields[0]] = fields[1]
                continue
            if "\t" not in line:
                continue
            key, value = line.split("\t", 1)
            entries.setdefault(key, []).extend(value.split())
    return entries, prefer


def load_seal_sources(opencc_data):
    """读 OpenCC 的小篆三张表。缺文件时给出明确路径，不静默降级。"""
    paths = {
        "seal": os.path.join(opencc_data, "SealCharacters.txt"),
        "variants": os.path.join(opencc_data, "SealVariants.txt"),
        "ts": os.path.join(opencc_data, "TSCharacters.txt"),
    }
    missing = [p for p in paths.values() if not os.path.exists(p)]
    if missing:
        raise SystemExit(
            "缺少 OpenCC 词典文件：\n  "
            + "\n  ".join(missing)
            + "\n用 --opencc-data 指向 OpenCC/data/dictionary，"
            "或把这几张表复制到本仓库。"
        )
    seal, seal_prefer = read_dict(paths["seal"])      # 篆 -> [隸定]
    variants, variants_prefer = read_dict(paths["variants"])  # 今 -> [隸定]
    ts, _ = read_dict(paths["ts"])                    # 繁 -> [简]
    return seal, seal_prefer, variants, variants_prefer, ts


def load_compat(opencc_data):
    """读 CJK 兼容表意文字 -> 统一表意文字，返回 {统一形: [兼容形, ...]}。

    `CJK_Compatibility_Ideographs.txt` 只收 UnicodeData 有分解映射的字；
    U+FA0E/FA0F/FA11/FA13/FA14 等 12 个没有分解，表里本来就没有，无法
    自动归一化，这里也不会凭空补。
    """
    path = os.path.join(opencc_data, "CJK_Compatibility_Ideographs.txt")
    if not os.path.exists(path):
        return {}, [f"缺少兼容表：{path}"]
    table, _ = read_dict(path)
    unified_to_compat = {}
    for compat, unified in table.items():
        if not unified:
            continue
        unified_to_compat.setdefault(unified[0], [])
        if compat not in unified_to_compat[unified[0]]:
            unified_to_compat[unified[0]].append(compat)
    return unified_to_compat, []


def _dedup(items):
    seen = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def load_bridge(path, seal_values):
    """读 seal_bridge.json，返回 {现代字: [隸定, ...]}。

    schema：
      {
        "entries": [
          {"trad": "參", "mckj": "曑", "source": "manual", "note": "..."}
        ]
      }
    `mckj` 必须在 SealCharacters 的目标集合里，否则跳过并告警；
    宁可少收，避免写出查不到的篆形。
    """
    if not path or not os.path.exists(path):
        return {}, []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    rows = data.get("entries", data) if isinstance(data, dict) else data
    bridge = {}
    warnings = []
    for row in rows:
        trad = row.get("trad") or row.get("simp")
        mckj = row.get("mckj")
        if not trad or not mckj:
            warnings.append(f"缺少 trad/mckj：{row!r}")
            continue
        if len(trad) != 1 or len(mckj) != 1:
            warnings.append(f"只收单字：{row!r}")
            continue
        if mckj not in seal_values:
            warnings.append(f"mckj 不在 SealCharacters 目标里：{trad} -> {mckj}")
            continue
        bridge.setdefault(trad, [])
        if mckj not in bridge[trad]:
            bridge[trad].append(mckj)
    return bridge, warnings


def load_jp(path=DEFAULT_JP):
    """读 jp_shinjitai.json 的 chars 段（1:1 新字体 -> 旧字体）。"""
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data.get("chars", [])


def build_map(opencc_data=DEFAULT_OPENCC_DATA,
              bridge_path=DEFAULT_BRIDGE,
              bridge_mode="safe",
              jp_path=DEFAULT_JP):
    """把各层数据折成 `seal_map`（可直接 json.dump）。

    seal_map：
      {
        "meta": {...},
        "seals": [
          {"seal": "𾍹", "mckj": "曑",
           "modern": ["參", "曑"], "targets": ["參", "参", "曑"]}
        ],
        "jp": [{"jp": "桜", "trad": "櫻", "seal": ["𾆂"]}]
      }

    `targets` 已经排好序：现代标准（繁）→ 简 → 隸定兜底。
    """
    seal, seal_prefer, variants, variants_prefer, ts = load_seal_sources(opencc_data)
    seal_values = {v for vals in seal.values() for v in vals}
    compat_map, compat_warnings = load_compat(opencc_data)

    # 现代 -> 隸定。OpenCC 表是基线；extended 模式再叠手工桥。
    bridge = {k: list(v) for k, v in variants.items()}
    warnings = list(compat_warnings)
    if bridge_mode == "extended":
        extra, extra_warnings = load_bridge(bridge_path, seal_values)
        warnings.extend(extra_warnings)
        for modern, mckjs in extra.items():
            bridge.setdefault(modern, [])
            for mckj in mckjs:
                if mckj not in bridge[modern]:
                    bridge[modern].append(mckj)

    # 隸定 -> 现代。`SealVariants` 的 @reverse-prefer 在这里生效。
    reverse = {}
    for modern, mckjs in bridge.items():
        for mckj in mckjs:
            reverse.setdefault(mckj, [])
            if modern not in reverse[mckj]:
                reverse[mckj].append(modern)
    for mckj, preferred in variants_prefer.items():
        moderns = reverse.get(mckj)
        if moderns and preferred in moderns:
            moderns.remove(preferred)
            moderns.insert(0, preferred)

    records = []
    for seal_char, mckjs in seal.items():
        # SealCharacters 当前一字一目标；仍按列表写，兼容将来多值。
        for mckj in mckjs:
            moderns = _dedup(reverse.get(mckj, []) + [mckj])
            targets = []
            for modern in moderns:
                targets.append(modern)
                for simp in ts.get(modern, [modern]):
                    if simp != modern:
                        targets.append(simp)
            targets = _dedup(targets)
            compat = []
            for target in targets:
                for compat_char in compat_map.get(target, []):
                    if compat_char not in targets and compat_char not in compat:
                        compat.append(compat_char)
            records.append({
                "seal": seal_char,
                "mckj": mckj,
                "modern": moderns,
                "targets": targets,
                "compat": compat,
            })
    records.sort(key=lambda r: ord(r["seal"]))

    # 现代字 -> 篆形，用于日本新字体单向。
    modern_to_seals = {}
    for record in records:
        for target in record["targets"]:
            modern_to_seals.setdefault(target, [])
            if record["seal"] not in modern_to_seals[target]:
                modern_to_seals[target].append(record["seal"])

    # @reverse-prefer（SealCharacters 版）是现代 -> 首选篆，例如 叡 -> 𽭹。
    for modern, preferred in seal_prefer.items():
        seals = modern_to_seals.get(modern)
        if seals and preferred in seals:
            seals.remove(preferred)
            seals.insert(0, preferred)

    jp_rows = []
    for row in load_jp(jp_path):
        jp_char, trad, simp = row.get("jp"), row.get("trad"), row.get("simp")
        if not jp_char or not trad:
            continue
        seals = modern_to_seals.get(trad) or modern_to_seals.get(simp) or []
        if seals:
            jp_rows.append({
                "jp": jp_char,
                "trad": trad,
                "seal": list(seals),
            })

    meta = {
        "seal_chars": len(records),
        "distinct_mckj": len({r["mckj"] for r in records}),
        "modern_chars": len(modern_to_seals),
        "compat_chars": len({c for r in records for c in r["compat"]}),
        "jp_chars": len(jp_rows),
        "bridge_mode": bridge_mode,
        "opencc_data": os.path.abspath(opencc_data),
    }
    return {
        "meta": meta,
        "warnings": warnings,
        "seals": records,
        "jp": jp_rows,
    }


def emit_dic(seal_map, out_dir=HERE, name="zh_SEAL", preferred_only=False,
             compat_mode="off"):
    """由 seal_map 写 `<name>.dic` / `<name>.aff`，返回统计。

    compat_mode：
      off   不处理兼容表意文字（默认）
      input 只加「兼容形 -> 篆」，解决词悦输入兼容形查不到的问题
      both  再加「篆 -> 兼容形」，让只有兼容形词头的辞典也能被篆查询命中
    """
    heads = {}

    def add(head, target):
        bucket = heads.setdefault(head, [])
        if target not in bucket:
            bucket.append(target)

    # 篆 -> 今：现代标准（繁）→ 简 → 隸定兜底。
    for record in seal_map["seals"]:
        for target in record["targets"]:
            add(record["seal"], target)
        if compat_mode == "both":
            for compat_char in record.get("compat", []):
                add(record["seal"], compat_char)

    # 今 -> 篆：同一现代字可能有多个篆形。
    modern_seals = {}
    for record in seal_map["seals"]:
        for target in record["targets"]:
            modern_seals.setdefault(target, [])
            if record["seal"] not in modern_seals[target]:
                modern_seals[target].append(record["seal"])
    for modern, seals in modern_seals.items():
        picked = seals[:1] if preferred_only else seals
        for seal_char in picked:
            add(modern, seal_char)

    # 兼容形 -> 篆。词悦的 stem() 会逐字展开，所以 compat 形也能拿到篆。
    if compat_mode in ("input", "both"):
        for record in seal_map["seals"]:
            for compat_char in record.get("compat", []):
                add(compat_char, record["seal"])

    # 日本新字体：只写单向，避免 篆 -> 日文 污染中文查询。
    for row in seal_map.get("jp", []):
        for seal_char in row["seal"]:
            add(row["jp"], seal_char)

    lines = []
    multi_heads = 0
    for head in sorted(heads, key=lambda h: tuple(ord(c) for c in h)):
        targets = heads[head]
        if len(targets) > 1:
            multi_heads += 1
            flag = "/" + HOMONYM_FLAG
        else:
            flag = ""
        for target in targets:
            lines.append(f"{head}{flag} st:{target}")

    dic_path = os.path.join(out_dir, name + ".dic")
    aff_path = os.path.join(out_dir, name + ".aff")
    with open(dic_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(str(len(lines)) + "\n")
        if lines:
            f.write("\n".join(lines) + "\n")
    with open(aff_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(AFF_TEMPLATE)

    return {
        "heads": len(heads),
        "entries": len(lines),
        "multi_heads": multi_heads,
        "compat_mode": compat_mode,
        "dic": dic_path,
        "aff": aff_path,
    }


AFF_TEMPLATE = """SET UTF-8
LANG zh
FLAG long
# 没有 affix 规则。`/Xx` 是未定义的兼容旗标，用来让同一 head 的多目标
# 在 hunspell 1.7.3–1.7.6 上不被去重（见 README「同一个 head 多行为
# 什么带 /Xx」）。字符级词头不含 `/`，所以不需要 ICONV/OCONV。
# 兼容表意文字走 .dic 的 compat st:（--compat），不走 ICONV：
# zh_CN.dic 已有兼容形词头，ICONV 只解决输入方向，反而会让那些词头
# 不可达。
"""
