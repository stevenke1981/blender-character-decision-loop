"""Check independently switchable clothing on a reopened file. Never save the test state."""
import bpy

scene = bpy.context.scene
view = bpy.context.view_layer
base = scene.collection.children['BASE']
groups = [scene.collection.children[name] for name in ('OUTFIT', 'BOTTOM', 'SHOES')]
if 'ACCESSORIES' in scene.collection.children:
    groups.append(scene.collection.children['ACCESSORIES'])


def meshes(col):
    return {o for o in col.all_objects if o.type == 'MESH'}


def visible(col):
    return {o for o in meshes(col) if o.visible_get()}


assert 'BaseBody' in base.all_objects
assert not base.hide_render and not base.hide_viewport
initial = visible(base)
assert base.all_objects['BaseBody'] in initial
used = {o.data for o in meshes(base)}
states = {c: (c.hide_viewport, c.hide_render) for c in groups}
for c in groups:
    data = {o.data for o in meshes(c)}
    assert data and not data.intersection(used), c.name + ' shares meshes or is empty'
    used.update(data)
    # A paired item must still have both sides, even if an entire side was removed.
    for ob in meshes(c):
        if ob.name.endswith(('.L', '.R')):
            other = ob.name[:-1] + ('R' if ob.name.endswith('.L') else 'L')
            assert other in c.all_objects, 'Missing ' + other
try:
    for enabled in [[], *[[g] for g in groups], groups, []]:
        for c in groups:
            c.hide_viewport = c.hide_render = c not in enabled
        view.update()
        assert visible(base) == initial
        for c in groups:
            expected = {o for o in meshes(c) if not o.name.startswith('Ink | ')} if c in enabled else set()
            assert visible(c) == expected, c.name + ' viewport'
            rendered = {o for o in meshes(c) if not o.hide_render and not c.hide_render}
            assert rendered == (meshes(c) if c in enabled else set()), c.name + ' render'
        print('PASS BASE', *(c.name for c in enabled))
finally:
    for c, (viewport, render) in states.items():
        c.hide_viewport, c.hide_render = viewport, render
    view.update()
