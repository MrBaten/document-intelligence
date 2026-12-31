Return every row of the goods or services table in `line_items`, in the printed order. Include every row even if there are many or if rows are identical. Never merge, skip or summarise rows.

- `description`: the text describing the item. If it continues on the next line, include that too.
- `quantity`, `unit_price`, `amount`: the number as printed, or null if that column is absent or empty. Never calculate a missing one.
- `evidence`: the row as printed, copied verbatim.
- `page`: the page the row is on.

Do not return column headings, subtotals, taxes, totals, payment details, or amounts carried forward from or to another page. If there are no item rows, return an empty list.
