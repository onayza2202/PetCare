def table(headers, rows):
    rows = [tuple(map(str, row)) for row in rows]
    if not rows:
        return "No records found."
    widths = [max(map(len, column)) for column in zip(headers, *rows)]
    return "\n".join(" | ".join(value.ljust(width) for value, width in zip(row, widths))
                     for row in [headers, tuple("-" * width for width in widths), *rows])


def record_table(records):
    rows = [record.to_dict() for record in records]
    return table(tuple(rows[0]), [tuple(row.values()) for row in rows]) if rows else "No records found."


def search(records, query, *attributes):
    needle = query.strip().casefold()
    return list(filter(lambda record: any(needle in str(getattr(record, field)).casefold()
                                          for field in attributes), records))
