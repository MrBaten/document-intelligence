Return these fields for the one invoice in the document. In amount fields, `value` holds only the number with its sign and currency mark as printed.

- `invoice_number`: the number of this invoice, credit note or receipt. Not an order, customer, delivery, tax or account number, and not the number of another invoice it refers to.
- `invoice_date`: the date the invoice was issued. Not the due, delivery, order or print date.
- `supplier_name`: the business that issued the invoice and gets paid.
- `customer_name`: the person or business being billed. If only a delivery address is printed, return null.
- `currency`: the currency code printed for the amounts, or the symbol if there is no code. Copy it as printed. A `$` stays `$`.
- `subtotal`: the printed sum before tax and shipping.
- `tax`: the printed total amount of tax (VAT, GST, sales tax). An amount, not a rate. If several taxes are printed without a combined amount, return null.
- `discount`: the printed discount on the whole invoice, not on one line.
- `shipping`: the printed charge for shipping, delivery or freight, if it is listed with the totals.
- `total`: the printed final amount of this invoice including tax. Not a balance that includes earlier invoices, not the cash handed over, and not the change.
