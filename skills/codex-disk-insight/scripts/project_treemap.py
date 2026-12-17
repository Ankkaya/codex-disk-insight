import os
from pathlib import Path


def directory_treemap(files, roots, trail=(), offset=0, *, overview=False):
    """Project the scanned files into a size-conserving, bounded treemap page."""
    levels = 2 if overview else 6
    page_size = 6 if overview else 24
    node_budget = 48 if overview else 420
    child_limit = 6 if overview else 48
    # Longest prefix first handles nested project roots. Match complete directory segments.
    prefixes = [(str(root), os.path.normcase(str(root)).rstrip(os.sep) + os.sep)
                for root in sorted(roots, key=lambda root:-len(root.parts))]
    tree = {}
    for file in files.values():
        if not file['size']:
            continue
        path = file['path']
        normalized = os.path.normcase(path)
        for root, prefix in prefixes:
            if normalized.startswith(prefix):
                parts = tuple(path[len(root.rstrip(os.sep)) + 1:].split(os.sep))
                if len(roots) > 1:
                    parts = (root, *parts)
                break
        else:
            parts = ('项目外引用', *Path(path).parts)
        if parts[:len(trail)] != trail:
            continue
        parts = parts[len(trail):]
        branch = tree
        for index, name in enumerate(parts[:levels]):
            item = branch.get(name)
            if item is None:
                directory = index + 1 < len(parts)
                item = branch[name] = {'name':name, 'value':0, 'directory':directory}
                if not directory:
                    item['path'] = path
            item['value'] += file['size']
            if index + 1 < min(levels, len(parts)):
                branch = item.setdefault('branches', {})

    def sorted_nodes(branch):
        return sorted(branch.values(), key=lambda item:(-item['value'], item['name'].casefold(), item['name']))

    def preview(item, budget):
        branch = item.pop('branches', None)
        if not branch or budget < 3:
            return item
        ordered = sorted_nodes(branch)
        count = min(len(ordered), child_limit, budget - 1)
        if count < len(ordered):
            count = min(count, budget - 2)
        children = ordered[:count]
        hidden = item['value'] - sum(child['value'] for child in children)
        extra = budget - 1 - count - bool(hidden)
        item['children'] = [preview(child, 1 + extra * child['value'] // item['value'])
                            for child in children]
        if hidden:
            item['children'].append({'name':'其余条目', 'value':hidden, 'remainder':True})
        return item

    rows = sorted_nodes(tree)
    total = sum(item['value'] for item in rows)
    page = rows[offset:offset + page_size]
    page_value = sum(item['value'] for item in page)
    available = node_budget - len(page)
    return {'items':[preview(item, 1 + available * item['value'] // page_value) for item in page],
            'count':len(rows), 'total':total, 'rest':total - page_value}
