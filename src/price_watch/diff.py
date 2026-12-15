from price_watch.models import Change, ChangeKind, Snapshot

# Report order follows the enum: new, removed, price_up, price_down, back_in_stock, out_of_stock.
KIND_ORDER = {kind: position for position, kind in enumerate(ChangeKind)}


def compare(
    old: dict[str, Snapshot], new: dict[str, Snapshot], include_removed: bool = True
) -> list[Change]:
    """List what changed between two runs (pure function: no database, no network).

    include_removed=False skips "removed" products. Use it when the two runs did not
    scrape the same number of pages, so a shorter run doesn't look like a mass removal.
    """
    changes: list[Change] = []

    for product_id in new.keys() - old.keys():
        item = new[product_id]
        changes.append(Change(product_id, item.title, ChangeKind.NEW, None, item.price_cents))

    if include_removed:
        for product_id in old.keys() - new.keys():
            item = old[product_id]
            changes.append(
                Change(product_id, item.title, ChangeKind.REMOVED, item.price_cents, None)
            )

    for product_id in old.keys() & new.keys():
        before, after = old[product_id], new[product_id]
        kinds: list[ChangeKind] = []

        if after.price_cents > before.price_cents:
            kinds.append(ChangeKind.PRICE_UP)
        elif after.price_cents < before.price_cents:
            kinds.append(ChangeKind.PRICE_DOWN)

        if after.in_stock and not before.in_stock:
            kinds.append(ChangeKind.BACK_IN_STOCK)
        elif before.in_stock and not after.in_stock:
            kinds.append(ChangeKind.OUT_OF_STOCK)

        # One row per fact: a price change and a stock change become 2 rows.
        for kind in kinds:
            changes.append(
                Change(product_id, after.title, kind, before.price_cents, after.price_cents)
            )

    return sorted(changes, key=lambda c: (KIND_ORDER[c.kind], c.title, c.product_id))
