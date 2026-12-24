"""Read-only public report projection; stored report contracts remain unchanged."""


def public_content(content: dict) -> dict:
    """Drop only the report format discriminator, not nested evidence kinds."""
    return {key: value for key, value in content.items() if key != "kind"}


def public_report(row: dict) -> dict:
    """Project a stored report row without modifying the canonical content."""
    return {**{key: value for key, value in row.items() if key != "kind"},
            "content": public_content(row["content"])}
