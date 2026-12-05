def split_sql(script: str) -> list[str]:
    out = []
    for chunk in script.split(";\n"):
        code = [ln for ln in chunk.splitlines() if ln.strip() and not ln.strip().startswith("--")]
        if code:
            out.append(chunk.strip().rstrip(";"))
    return out
