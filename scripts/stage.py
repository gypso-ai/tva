"""Empty stage: plain background, camera and three lights. No set, no props."""
import math
import bpy
from mathutils import Vector
import tva_lib as L

FPS = 24


def setup(size=1080, samples=16):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_EEVEE'
    sc.render.resolution_x = sc.render.resolution_y = size
    sc.render.fps = FPS
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGB'
    sc.view_settings.view_transform = 'Standard'
    sc.eevee.taa_render_samples = samples
    sc.eevee.use_shadows = False
    w = bpy.data.worlds.new('Plain')
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes['Background']
    bg.inputs[0].default_value = L.hex_rgba('#24130B')
    bg.inputs[1].default_value = 1.0

    coll = bpy.data.collections.new('MissMinutes')
    sc.collection.children.link(coll)
    rig = bpy.data.collections.new('Camera_Lights')
    sc.collection.children.link(rig)

    cd = bpy.data.cameras.new('Cam')
    cd.lens = 112
    cam = bpy.data.objects.new('Cam', cd)
    rig.objects.link(cam)
    cam.location = (0, -13.6, 1.90)
    cam.rotation_euler = (math.radians(90), 0, 0)
    sc.camera = cam

    def area(name, loc, energy, size_, col, target=(0, 0, 1.8)):
        ld = bpy.data.lights.new(name, 'AREA')
        ld.energy, ld.size, ld.color = energy, size_, col
        ob = bpy.data.objects.new(name, ld)
        rig.objects.link(ob)
        ob.location = loc
        ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    area('Key', (-3.4, -7.5, 5.6), 620, 5.0, (1.0, 0.95, 0.88))
    area('Fill', (4.6, -6.5, 1.6), 200, 5.0, (1.0, 0.86, 0.74))
    area('Rim', (2.6, 3.2, 5.0), 420, 3.0, (1.0, 0.80, 0.60))
    return sc, coll
