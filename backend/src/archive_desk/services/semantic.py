"""用系统离线句向量在当前筛选范围内计算相似度。"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROGRAM = """
import Foundation
import NaturalLanguage
let input = try JSONDecoder().decode([String].self, from:FileHandle.standardInput.readDataToEndOfFile())
let language = NLLanguageRecognizer.dominantLanguage(for:input[0]) ?? .english
guard let model = NLEmbedding.sentenceEmbedding(for: language),
      let query = model.vector(for:input[0]) else { exit(2) }
func norm(_ v:[Double])->Double { sqrt(v.reduce(0){ $0 + $1 * $1 }) }
let length = norm(query)
let scores = input.dropFirst().map { text -> Double in
    guard let v=model.vector(for:text) else { return 0 }
    let total = length * norm(v)
    if total == 0 { return 0 }
    return zip(query,v).reduce(0){ $0 + $1.0 * $1.1 } / total
}
FileHandle.standardOutput.write(try JSONEncoder().encode(scores))
"""


def scores(question, texts):
    if not texts:
        return {}
    if sys.platform != "darwin" or not shutil.which("swift"):
        raise ValueError("离线句向量需要 macOS 和 Swift，可关闭此项后向宿主 AI 提问")
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "query.swift"
        script.write_text(PROGRAM, encoding="utf-8")
        try:
            result = subprocess.run(
                ["swift", str(script)],
                input=json.dumps([question, *texts], ensure_ascii=False).encode(),
                capture_output=True,
                timeout=120,
                check=True,
            )
        except subprocess.SubprocessError as exc:
            raise ValueError(
                "当前语言的句向量模型不可用或查询超时，请缩小范围或关闭句向量"
            ) from exc
        return dict(zip(texts, json.loads(result.stdout), strict=True))
