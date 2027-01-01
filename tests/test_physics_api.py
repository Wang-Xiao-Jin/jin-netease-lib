# -*- coding: utf-8 -*-
import unittest
from test_physics import World as Scene, Actor, STEP
from jin_netease_lib import physics as px


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()
        self.world = px.World(self.scene, 0, self.scene, px.Policy({}, 24))
        self.world.define('crate', px.Box((.5, 1., .5)), layer='prop')

    def create(self, name='box', pos=(.5, 3., .5)):
        self.scene.actors[name] = Actor(pos)
        return self.world.attach(name, 0, 'crate')

    def tick(self):
        self.world.before_step(STEP)
        self.world.after_step(STEP)

    def test_scope_and_lifecycle(self):
        b = self.create()
        self.world.configure(diagnostics=True)
        self.world.layer('prop').configure(gravity_enabled=False)
        b.configure(gravity_enabled=True)
        self.tick()
        self.assertEqual(b.explain('gravity_enabled')['source'], 'body')
        b.reset('gravity_enabled')
        self.tick()
        self.assertTrue(b.phys.disabled)
        self.assertEqual(self.world.get_statistics()['steps'], 2)
        self.world.layer('prop').reset('gravity_enabled')
        self.tick()
        self.assertFalse(b.phys.disabled)
        self.world.remove('box')
        self.assertRaises(RuntimeError, b.configure, sleep=False)

    def test_atomic_invalid_and_zero(self):
        b = self.create()
        self.assertRaises(ValueError, b.configure, sleep=False, restitution=2.)
        self.assertRaises(KeyError, b.configure, typo=True)
        b.configure(restitution=0, lock_rotation=(True, False, True))
        b.phys.spin = (3., 1., 2.)
        self.tick()
        self.assertTrue(b.options['sleep'])
        self.assertEqual(b.options['restitution'], 0)
        self.assertEqual(b.phys.spin, (0., 1., 0.))
        self.assertTrue(b.apply_impulse_at_center((0., 2., 0.)))
        self.assertEqual(b.phys.force, (0., 2., 0.))

    def test_one_way_order_and_independent_ray_mask(self):
        self.world.define('wall', px.Box((.5, 1., .5)), layer='passive')
        self.world.pair('passive', 'prop', px.B_ONLY)
        self.scene.actors['target'] = Actor((1., 3., .5))
        target = self.world.attach('target', 0, 'wall')
        source = self.create()
        source.phys.velocity = (2., 0., 0.)
        source.configure(query_mask=px.PICK)
        self.tick()
        self.assertEqual(source.phys.velocity[0], 0.)
        self.assertEqual(target.phys.velocity[0], 0.)
        self.assertFalse(hasattr(target.phys, 'force'))
        ray = ((0., 3.5, .5), (1., 0., 0.), 3.)
        self.assertEqual(self.world.raycast(ray, 0, px.PICK)[0], 'box')
        self.assertEqual(self.world.raycast(ray, 0, px.ATTACK)[0], 'target')
        self.assertRaises(ValueError, self.world.pair, 'prop', 'player', px.BOTH)

    def test_sensor_begin_stay_end_no_push(self):
        a = self.create()
        b = self.create('other', (1., 3., .5))
        a.phys.velocity = (2., 0., 0.)
        events = []
        self.world.pair('prop', 'prop', px.SENSOR, px.BEGIN | px.STAY | px.END)
        self.world.on_contact(lambda event, first, second: events.append(event))
        self.tick()
        self.tick()
        self.world.pair('prop', 'prop', px.IGNORE)
        self.tick()
        self.assertEqual(events, [px.BEGIN, px.STAY, px.END])
        self.assertEqual(a.phys.velocity[0], 2.)
        self.assertFalse(hasattr(b.phys, 'force'))

    def test_center_and_mirrored_offset_impacts(self):
        from jin_netease_lib import space
        out = []
        for dy in (0., .36, -.36):
            self.setUp()
            first = self.create('a', (.5, 3. + dy, .5))
            second = self.create('b', (1., 3., .5))
            def install(body):
                actor = body.phys
                def push(force, mode, point=None):
                    dv = space.scale(force, 1. / actor.mass)
                    actor.velocity = space.add(actor.velocity, dv)
                    if point:
                        arm = space.subtract(point, space.add(actor.pos, (0., .5, 0.)))
                        actor.point = point
                        actor.spin = tuple(v / inertia for v, inertia in
                                           zip(space.cross(arm, dv), self.world.policy.shapes['crate'].inertia))
                    return True
                actor.AddForceAtPos = actor.AddForce = push
            install(first)
            install(second)
            first.phys.velocity = (4., 0., 0.)
            self.tick()
            out.append(first.phys.spin[2])
            self.assertAlmostEqual(first.phys.velocity[0] + second.phys.velocity[0], 4.)
            if dy:
                recipient = first if hasattr(first.phys, 'point') else second
                self.assertAlmostEqual(recipient.phys.point[1], 3.5 + dy * .5)
            else:
                self.assertFalse(hasattr(second.phys, 'point'))
        self.assertEqual(out[0], 0.)
        self.assertLess(out[1], 0.)
        self.assertAlmostEqual(out[1], -out[2])

    def test_contact_torque_can_be_disabled(self):
        a = self.create('a', (.5, 3.35, .5))
        b = self.create('b', (1., 3., .5))
        self.world.configure(contact_torque=False)
        a.phys.velocity = (4., 0., 0.)
        self.tick()
        self.assertEqual(a.phys.spin, (0., 0., 0.))
        self.assertEqual(b.phys.velocity[0], 2.)
        self.assertEqual(a.phys.force[0] / a.phys.mass, -2.)

    def test_face_clipping_and_mass_distribution(self):
        from jin_netease_lib.contacts import manifold
        from jin_netease_lib.geometry import Box
        a, b = Box((0., .3, 0.), (.5,)*3), Box((1., 0., 0.), (.5,)*3)
        pts = manifold(a, b, (-1., 0., 0.))
        self.assertEqual(len(pts), 4)
        self.assertTrue(all(abs(p[0] - .5) < 1e-7 for p in pts))
        shape = px.Box((1., 1., 1.))
        self.assertEqual(shape.center, (0., .5, 0.))
        self.assertAlmostEqual(shape.inertia[1], 1. / 6)

    def test_swept_center_collision_has_no_gravity_bias(self):
        a = self.create('a')
        b = self.create('b', (1.175, 3., .5))
        a.phys.velocity = (4., -1., 0.)
        b.phys.velocity = (0., -1., 0.)
        self.tick()
        self.assertEqual(a.phys.spin, (0., 0., 0.))
        self.assertTrue(hasattr(b.phys, 'force'))

    def test_projection_and_compound_bounds_match_reference(self):
        from jin_netease_lib import geometry as g, sweep, space
        from random import Random
        random = Random(105)
        def vec():
            return tuple(random.uniform(-2., 2.) for i in range(3))
        for i in range(80):
            axes = (vec(), vec(), vec()) if i else g.WORLD_AXES
            boxes = [g.Box(vec(), tuple(map(abs, vec())), axes) for j in range(1+i%3)]
            low, high = sweep.bounds(boxes)
            for k, axis in enumerate(g.WORLD_AXES + (vec(),)):
                radii = [sum(abs(space.dot(a, axis))*s for a, s in zip(b.axes, b.half)) for b in boxes]
                for b, r in zip(boxes, radii):
                    self.assertAlmostEqual(b.radius(axis), r, places=12)
                if k < 3:
                    self.assertAlmostEqual(low[k], min(b.center[k]-r for b, r in zip(boxes, radii)), places=12)
                    self.assertAlmostEqual(high[k], max(b.center[k]+r for b, r in zip(boxes, radii)), places=12)

    def test_fast_sweep_retains_rotation_and_floor_contacts(self):
        from jin_netease_lib import geometry as g, sweep
        self.scene.solid.add((0, 0, 0))
        terrain = sweep.Terrain(self.scene, 0)
        box = g.Box((.5, 1.21, .5), (.45, .2, .4))
        for move in (sweep.ZERO, (0., -.2, 0.), (.1, -.2, .3)):
            for turn in (sweep.ZERO, (.3, 0., 0.)):
                terrain.fast_sweep = False
                expected = terrain.contacts((box,), box.center, move, turn)
                terrain.fast_sweep = True
                self.assertEqual(expected, terrain.contacts((box,), box.center, move, turn))

    def test_joint_support_balances_contacts_without_pinning_a_free_edge(self):
        from jin_netease_lib.step import fixed_groups, support_motion
        groups = list(fixed_groups([(1, 2), (2, 3), (3, 1)]))
        self.assertEqual([set(a) for a in groups], [set([1, 2, 3])])
        contacts = [((x, 0., z), .001) for x in (-.5, .5) for z in (-.3, .3)]
        result = support_motion(contacts, (0., .5, 0.), .2, -1., .08, -.12, .05)
        for component in result:
            self.assertAlmostEqual(component, 0., places=4)
        self.assertLess(support_motion(contacts, (.9, .5, 0.), .2, -1., 0., 0., .05)[2], 0.)
        body = self.create()
        body.configure(joint_support=False)
        self.tick()
        self.assertFalse(body.options['joint_support'])

    def test_fluid_force_debug_and_switches(self):
        body = self.create()
        lines = []
        self.world.policy.debug_draw = px.DebugLines(lambda a, b, kind: lines.append(kind))
        self.world.policy.medium = lambda b, p: dict(surface=5., flow=(4., 0., 0.))
        body.configure(water_drag=10., buoyancy=20., debug_draw=True, air_drag=1.)
        self.tick()
        self.assertGreater(body.phys.velocity[0], 0.)
        self.assertGreater(body.phys.velocity[1], 0.)
        self.assertEqual(12, lines.count('box'))
        self.assertEqual(3, lines.count('center'))
        body.reset('water_drag', 'buoyancy', 'debug_draw', 'air_drag')
        self.tick()
        self.assertEqual(15, len(lines))

    def test_soft_body_floor_pin_pause_and_tear(self):
        self.scene.solid.add((0, 0, 0))
        points = [(.3, 1.2, .5), (.6, 1.2, .5)]
        mesh = self.world.add_soft(px.SoftBody(points, [(0, 1)], [0]), 0)
        mesh.impulse(1, (0., -2., 0.))
        for i in range(18):
            self.tick()
        self.assertEqual(points[0], mesh.points[0])
        self.assertGreaterEqual(mesh.points[1][1], 1.019)
        mesh.enabled = False
        frozen = list(mesh.points)
        self.tick()
        self.assertEqual(frozen, mesh.points)
        self.assertTrue(self.world.remove_soft(mesh))
        mesh = px.SoftBody(points, [(0, 1)], [0], tear=1.1)
        mesh.impulse(1, (10., 0., 0.))
        mesh.step(.04)
        self.assertEqual([(0, 1)], mesh.broken)
        self.assertFalse(mesh.edges)

    def test_fracture_once_and_part_velocities(self):
        hits = []
        self.scene.solid.add((0, 2, 0))
        body = self.create()
        self.world.policy.fracture = lambda *args: hits.append(args)
        body.configure(break_impulse=2.)
        for i in range(2):
            body.phys.velocity = (0., -6., 0.)
            self.tick()
        self.assertEqual(1, len(hits))
        body.phys.spin = (0., 0., 1.)
        shape = px.Box((1, 1, 1), [((x, .5, 0.), (.25, .5, .5)) for x in (-.25,.25)])
        parts = list(px.fragments(body, body.phys.pos, shape))
        self.assertAlmostEqual(sum(row[3] for row in parts), body.phys.mass)
        self.assertAlmostEqual(parts[1][4][1]-parts[0][4][1], .5)

    def test_explicit_inertia_and_com(self):
        shape = px.Box((1., 1., 1.), center=(0., .25, 0.), inertia=(1., 1., 2.))
        self.world.define('custom', shape)
        phys = self.scene.actors['new'] = Actor((0., 4., 0.))
        obj = self.world.attach('new', 0, 'custom')
        obj.apply_impulse((phys.mass, 0., 0.), (0., 5.25, 0.))
        self.assertAlmostEqual(phys.spin[2], -.5)

    def test_joint_parameter_failure_rolls_back(self):
        class Backend(object):
            removed = []
            def CreateRevoluteJoint(self, *args):
                return 0
            def SetRevoluteJointDrive(self, *args):
                return False
            def DestroyJoint(self, key):
                self.removed.append(key)
        a, b = self.create(), self.create('second')
        backend = self.scene.actors[0] = Backend()
        self.assertRaises(RuntimeError, self.world.connect, a, b, (0.,0.,0.), px.HINGE, motor=(2.,1.))
        self.assertEqual([0], backend.removed)
        self.assertFalse(self.world.joints)
        self.assertRaises(ValueError, self.world.connect, a, b, (0.,0.,0.), px.BALL, motor=(2.,1.))

    def test_rounded_rays_graze_and_miss_envelope_corners(self):
        self.world.define('ball', px.Sphere(.5))
        self.scene.actors['sphere'] = Actor((0., 0., 0.))
        self.world.attach('sphere', 0, 'ball')
        self.assertIsNone(self.world.raycast(((-2., .95, .45), (1.,0.,0.), 5.), 0))
        hit = self.world.raycast(((-2., .8, 0.), (1.,0.,0.), 5.), 0)
        self.assertAlmostEqual(hit[1][0], -.4, places=6)
        self.assertAlmostEqual(hit[2][0], -.8, places=4)
        self.assertIsNone(self.world.raycast(((-2., .8, 0.), (1.,0.,0.), 1.), 0))

    def test_hull_capsule_and_high_speed_cast(self):
        from jin_netease_lib import sweep
        q = (0.,0.,0.,1.)
        capsule = px.Capsule(.25, 1.).colliders((0.,0.,0.),q)[0]
        hit = sweep.ray_shape(((-2., 1.4, 0.), (1.,0.,0.), 5.), capsule)
        self.assertAlmostEqual(hit[0][0], -.2, places=6)
        vertices = [(0.,0.,0.), (1.,0.,0.), (0.,1.,0.), (0.,0.,1.)]
        hull = px.Convex(vertices).colliders((0.,0.,0.),q)[0]
        hit = sweep.ray_shape(((2., .2, .2), (-1.,0.,0.), 3.), hull)
        self.assertAlmostEqual(hit[0][0], .6)
        self.assertIsNone(sweep.ray_shape(((2., .8, .8), (-1.,0.,0.), 3.), hull))
        self.assertRaises(ValueError, px.Convex, vertices[:3]+[(1.,1.,0.)])
        wall = sweep.axis_box((2.,-1.,-1.),(2.01,2.,1.))
        self.assertAlmostEqual(px.cast(capsule, wall, (100.,0.,0.))[0], .0175)
        sphere = px.Sphere(.5).colliders((0.,0.,0.),q)[0]
        other = px.Sphere(.5).colliders((5.,.6,0.),q)[0]
        self.assertAlmostEqual(px.cast(sphere, other, (10.,0.,0.))[0], .42, places=6)

    def test_pair_cache_never_reuses_overlap_or_impulses(self):
        from jin_netease_lib.contacts import Neighbors
        a, b = self.create(), self.create('b')
        self.world.configure(diagnostics=True)
        self.world.policy.settings.flush()
        shape = self.world.policy.shapes['crate']
        q = (0.,0.,0.,1.)
        boxes = shape.colliders((0.,0.,0.), q)
        target = shape.colliders((.6,0.,0.), q)
        n = Neighbors(self.world, 0, .05, self.world.policy)
        self.assertAlmostEqual(n.contact(a,b,boxes,target,(1.,0.,0.))[0], .1)
        n.cache, n.next_cache = n.next_cache, {}
        self.assertIsNone(n.contact(a,b,boxes,target,(-1.,0.,0.)))
        self.assertEqual(1, self.world.get_statistics()['cache_hits'])
        self.assertFalse(n.next_cache)
        target = shape.colliders((1.3,.5,0.), (0.,0.,.70710678,.70710678))
        self.assertAlmostEqual(n.contact(a,b,boxes,target,(1.,0.,0.))[0], .05)

    def test_spinning_bar_hits_thin_target(self):
        from jin_netease_lib.contacts import Neighbors
        self.world.define('bar', px.Box((2., .08, .08)))
        self.scene.actors['bar'] = Actor((0.,0.,0.))
        body = self.world.attach('bar', 0, 'bar')
        n = Neighbors(self.world, 0, .05, self.world.policy)
        n.spins[body.actor] = (0.,0.,22.)
        q = (0.,0.,0.,1.)
        bar = self.world.policy.shapes['bar'].colliders((0.,0.,0.),q)
        target = px.Box((.04,.04,.04)).colliders((.6,.62,0.),q)
        self.assertIsNotNone(n.angular_hit(body, bar, target, (0.,0.,0.)))
        body.configure(angular_ccd=False)
        self.world.policy.settings.flush()
        self.world.policy.settings.resolve(body)
        self.assertIsNone(n.angular_hit(body, bar, target, (0.,0.,0.)))

    def test_debug_frame_projection(self):
        lines = []
        draw = px.DebugLines(lambda a,b,k: lines.append((a,b,k)))
        shape = px.Capsule(.15,.5)
        draw(None, shape.colliders((0.,0.,0.),(0.,0.,0.,1.)), (.0,.4,.0), [((.0,.0,.0), (0.,1.,0.), 1.)])
        svg = px.DebugLines.svg(lines)
        self.assertIn('viewBox=', svg)
        self.assertEqual(svg.count('<path'), len(lines))
        self.assertIn('#ee4158', svg)

    def test_swept_filter_covers_rotating_offset_parts_and_mirrored_translation(self):
        from jin_netease_lib.contacts import turn_envelope, reachable
        from jin_netease_lib import sweep, space, geometry
        from random import Random
        rnd = Random(834)
        def vec():
            return tuple(rnd.uniform(-3., 3.) for i in range(3))
        for case in range(40):
            pivot, travel, turn = vec(), vec(), vec()
            boxes = tuple(geometry.Box(vec(), (.25, .5, .01)) for i in range(3))
            envelope = turn_envelope(boxes, pivot, turn)
            for t in (0., .1, .25, .47, .8, 1.):
                for b in sweep.rotated(boxes, pivot, travel, turn, t):
                    corner = b.center
                    for axis, h in zip(b.axes, b.half):
                        corner = space.add(corner, space.scale(axis, h))
                    self.assertTrue(reachable(envelope, (corner,corner), travel))
                    self.assertTrue(reachable((corner,corner), envelope, space.scale(travel, -1.)))
        self.assertFalse(reachable(((0.,)*3,(1.,)*3), ((2.,)*3,(3.,)*3), (1., .9, 1.)))
        self.assertTrue(reachable(((0.,)*3,(1.,)*3), ((2.,)*3,(3.,)*3), (1., 1., 1.)))

    def test_filter_switch_preserves_pair_results_and_skips_distant_casts(self):
        from jin_netease_lib.contacts import Neighbors
        from jin_netease_lib.sweep import ZERO
        a, b = self.create(), self.create('b', (1.6, 3., .5))
        shape = self.world.policy.shapes['crate']
        boxes = shape.colliders(a.phys.pos, a.phys.rotation)
        for enabled in (True, False):
            a.configure(swept_bounds=enabled)
            self.world.policy.settings.flush()
            self.world.policy.settings.resolve(a)
            n = Neighbors(self.world, 0, .05, self.world.policy)
            called = []
            def hit(*args):
                called.append(True)
            n.contact = hit
            n.transfer(a, boxes[0], boxes, ZERO)
            self.assertEqual(int(not enabled), len(called))
            n.transfer(a, boxes[0], boxes, (40.,0.,0.))
            self.assertEqual(1 + int(not enabled), len(called))

    def test_sleeping_cell_keeps_external_candidates_and_rechecks_next_frame(self):
        from jin_netease_lib.contacts import Neighbors
        self.create()
        self.scene.actors['mob'] = Actor((.5,3.,.5))
        first = Neighbors(self.world, 0, .05, self.world.policy)
        key = (0,0,0)
        self.assertEqual(('mob',), first.external_cell(key))
        self.assertIn('box', first.cell_actors(key))
        self.scene.actors['new'] = Actor((.5,3.,.5))
        self.assertIn('new', Neighbors(self.world, 0, .05, self.world.policy).external_cell(key))

    def test_query_change_keeps_bodies_asleep_and_disabling_floor_wakes(self):
        self.scene.solid.add((0, 2, 0))
        self.scene.solid.add((2, 2, 0))
        a = self.create()
        b = self.create('b', (2.5,3.,.5))
        for body in (a,b):
            self.world.policy.settings.resolve(body)
            self.world.rest.park(body, body.phys.pos, body.phys.rotation)
        a.configure(query_mask=4)
        self.tick()
        self.assertTrue(a.parked and b.parked)
        self.assertEqual(a.options['query_mask'], 4)
        self.world.pair('prop','block',px.IGNORE)
        self.tick()
        self.assertFalse(a.parked or b.parked)

    def test_disable_support_even_if_raycast_refreshed_settings(self):
        self.world.define('stand', px.Box((.5,1.,.5)), layer='stand')
        self.scene.actors['base'] = Actor((.5,2.,.5))
        a = self.world.attach('base', 0, 'stand')
        b = self.create()
        self.scene.solid.add((0, 1, 0))
        self.world.rest.park(a, a.phys.pos, a.phys.rotation)
        self.world.rest.park(b, b.phys.pos, b.phys.rotation, a)
        self.world.pair('prop', 'stand', px.IGNORE)
        self.world.policy.settings.flush()
        self.world.raycast(((0.,3.5,.5),(1.,0.,0.),2.),0)
        self.tick()
        self.assertTrue(a.parked)
        self.assertFalse(b.parked)

    def test_flat_descent_matches_full_cast_and_does_not_snap_edges(self):
        from jin_netease_lib import geometry as g, sweep
        from math import sin, cos
        terrain = sweep.Terrain(self.scene, 0)
        self.scene.solid.add((0,0,0))
        for yaw in (0.,.32,.71,1.25):
            axes = ((cos(yaw),0.,sin(yaw)),g.UP,(-sin(yaw),0.,cos(yaw)))
            for x in (.5, .99, 1.02, 1.8):
                for low in (.99,1.,1.001,1.2):
                    box = g.Box((x,low+.4,.5),(.3,.4,.3),axes)
                    args = ((box,),box.center,(0.,-.1,0.),(0.,.1,0.))
                    terrain.fast_sweep = False
                    old, old_turn = terrain.contacts(*args)
                    terrain.fast_sweep = True
                    hits, turn = terrain.contacts(*args)
                    self.assertEqual(old_turn,turn)
                    self.assertEqual(len(old),len(hits))
                    for a,b in zip(old,hits):
                        self.assertEqual(a[1],b[1])
                        self.assertAlmostEqual(a[0],b[0])
                        self.assertAlmostEqual(a[2],b[2])

    def test_pose_cache_and_planar_sweep_are_conservative(self):
        from jin_netease_lib.contacts import Neighbors, planar_bounds, reachable
        from jin_netease_lib import space
        from random import Random
        n = Neighbors(self.world,0,.05,self.world.policy)
        a = self.create()
        q = a.phys.rotation
        initial = n.colliders(a, a.phys.pos, q)
        self.assertIs(n.colliders(a, a.phys.pos, q), initial)
        self.assertIsNot(n.colliders(a, (1.,1.,1.), q), initial)
        r = Random(121)
        def v():
            return tuple(r.uniform(-2.,2.) for k in range(3))
        for unused in range(500):
            b = v()
            one = ((0.,0.,0.), (1.,1.,1.))
            two = (b, space.add(b, (1.,1.,1.)))
            first, second = v(), v()
            if reachable(one,two,space.subtract(first,second)):
                l = planar_bounds(one,first,1.)
                h = planar_bounds(two,second,1.)
                self.assertTrue(l[1]>=h[0] and l[0]<=h[1] and l[3]>=h[2] and l[2]<=h[3])

    def test_projection_of_mass_onto_support_patch(self):
        from jin_netease_lib.contacts import reaction_arm
        top = (0.,1.,0.)
        points = [(-1.,0.,-1.),(-1.,0.,1.),(1.,0.,1.),(1.,0.,-1.)]
        self.assertEqual(reaction_arm(points+points,top), (0.,0.,0.))
        self.assertEqual(reaction_arm(points[:2],top), (-1.,0.,0.))
        self.assertEqual(reaction_arm(points,(2.,1.,2.)), (-1.,0.,-1.))
        self.assertEqual(reaction_arm(points[:1],top), (-1.,0.,-1.))

    def test_bridge_sleeps_on_both_and_tips_if_either_disappears(self):
        for remove in ('left','right'):
            self.setUp()
            self.scene.solid.add((0,0,0))
            for name,x in [('left',.17),('right',.83)]:
                b = self.create(name,(x,1.,.5))
                self.world.rest.park(b,b.phys.pos,b.phys.rotation)
            top = self.create('top',(.5,2.,.5))
            for _ in range(6):
                self.tick()
                top.phys.velocity = (0.,0.,0.)
            self.assertTrue(top.parked)
            self.assertEqual(set(b.actor for b in top.supporters),set(['left','right']))
            self.world.remove(remove)
            del self.scene.actors[remove]
            self.tick()
            self.assertFalse(top.parked)
            self.assertGreater(top.phys.spin[2]*(1 if remove=='left' else -1),.001)

    def test_overhang_switch_and_friction_threshold(self):
        from jin_netease_lib.step import slide
        from jin_netease_lib.geometry import UP
        from jin_netease_lib.sweep import ZERO
        self.assertEqual(slide((.7,0.,0.),UP,1.,.4,static=.8), ZERO)
        self.assertAlmostEqual(slide((1.,0.,0.),UP,1.,.4,static=.8)[0],.6)
        self.assertAlmostEqual(slide((.7,0.,0.),UP,1.,.4,[( (1.,0.,0.),.2)],.8)[0],.2)
        self.scene.solid.add((0,0,0))
        b = self.create('base',(.17,1.,.5))
        self.world.rest.park(b,b.phys.pos,b.phys.rotation)
        top = self.create('top',(.5,2.,.5))
        top.configure(support_polygon=False)
        self.tick()
        self.assertEqual(top.phys.spin,ZERO)
        self.world.rest.park(top,top.phys.pos,top.phys.rotation,b)
        self.assertTrue(top.parked)
        top.configure(support_polygon=True)
        top.phys.velocity = ZERO
        self.tick()
        self.assertLess(top.phys.spin[2],0.)

    def test_sweep_fast_path_is_local_to_one_cast(self):
        from jin_netease_lib import geometry as g, sweep
        terrain = sweep.Terrain(self.scene, 0)
        self.scene.solid.add((0,0,0))
        box = g.Box((.5,1.5,.5),(.25,.5,.25),g.WORLD_AXES)
        terrain.contacts((box,),box.center,(0.,-.1,0.),(0.,.12,0.))
        self.assertTrue(terrain.flat_clear)
        terrain.contacts((box,),box.center,(.1,-.1,0.),(0.,.12,0.))
        self.assertFalse(terrain.flat_clear)

    def test_free_edge_rotates_out_instead_of_rocking_over_the_same_point(self):
        from math import sin, cos
        from jin_netease_lib import space
        self.scene.solid.add((0,0,0))
        b = self.create('base',(.17,1.,.5))
        self.world.rest.park(b,b.phys.pos,b.phys.rotation)
        upper = self.create('upper',(.5,2.,.5))
        a = upper.phys
        angle = 0.
        center = (.5,2.5,.5)
        for _ in range(10):
            self.world.before_step(STEP)
            a.velocity = space.add(a.velocity,(0.,-1.2,0.))
            center = space.add(center,space.scale(a.velocity,.05))
            angle += a.spin[2]*.05
            a.rotation = (0.,0.,sin(angle*.5),cos(angle*.5))
            a.pos = space.subtract(center,space.rotate((0.,.5,0.),a.rotation))
            self.world.after_step(STEP)
        self.assertGreater(center[0], .65)
        self.assertLess(angle, -.2)
        self.assertLess(center[1], 2.48)
        self.assertFalse(upper.parked)

    def test_group_contact_recovers_a_shallow_buried_corner(self):
        from jin_netease_lib import geometry as g, sweep
        from jin_netease_lib.step import floor_points
        self.scene.solid.add((0,0,0))
        terrain = sweep.Terrain(self.scene, 0)
        def sample(depth):
            box = g.Box((.5,1.5-depth,.5),(.25,.5,.25),g.WORLD_AXES)
            return list(floor_points(terrain,(box,)))
        self.assertEqual(len(sample(.068)),4)
        self.assertEqual(len(sample(.3)),0)

    def test_parked_cache_validates_pose_shape_and_runtime_switch(self):
        from jin_netease_lib.contacts import Neighbors
        b = self.create()
        self.scene.solid.add((0,2,0))
        self.world.rest.park(b,b.phys.pos,b.phys.rotation)
        def sample():
            n = Neighbors(self.world,0,.05,self.world.policy)
            return n.prop(b.actor)[0]
        first = sample()
        self.assertIs(first, sample())
        b.phys.pos = (.51,3.,.5)
        self.assertNotEqual(first[0].center,sample()[0].center)
        b.phys.pos = (.5,3.,.5)
        b.phys.rotation = (0.,0.,1.,0.)
        self.assertNotEqual(first[0].center,sample()[0].center)
        b.phys.rotation = (0.,0.,0.,1.)
        old = self.world.policy.shapes['crate']
        self.world.policy.shapes['crate'] = px.Box((.8,1.,.5))
        self.assertNotEqual(first[0].half,sample()[0].half)
        self.world.policy.shapes['crate'] = old
        b.configure(contact_cache=False)
        self.world.policy.settings.flush()
        self.assertIsNot(first,sample())
        b.reset('contact_cache')
        self.world.policy.settings.flush()
        self.assertIs(first,sample())
        b.activate(self.world)
        self.assertIsNone(b.park_geometry)
        self.assertIsNot(first,sample())

    def test_rolling_contact_direction_limit_and_no_energy_from_rest(self):
        from jin_netease_lib.step import rolling_spin, MAX_SPIN, ZERO
        for direction in (-1., 1.):
            spin = rolling_spin((0.,1.,0.), (direction*5.,0.,0.), 1., .2)
            self.assertAlmostEqual(spin[2], -direction*5.)
            self.assertEqual(spin[1], 1.)
        self.assertEqual(rolling_spin(ZERO, ZERO, 4., .2), ZERO)
        self.assertEqual(rolling_spin(ZERO, (0.,0.,7.), 0., .2), ZERO)
        self.assertEqual(rolling_spin(ZERO,(0.,0.,15.),10.,.1)[0], MAX_SPIN)

    def test_rolling_corner_crosses_a_floor_seam_but_still_hits_a_step(self):
        from jin_netease_lib import geometry as g, sweep
        box = g.Box((.85,1.095,.5),(.1,.1,.1),g.WORLD_AXES)
        travel = (.3,0.,0.)
        axes = sweep.axes_for(box.axes,g.WORLD_AXES)
        seam = sweep.axis_box((1.,0.,0.),(2.,1.,1.))
        curb = sweep.axis_box((1.,0.,0.),(2.,1.125,1.))
        self.assertIsNotNone(sweep._crossing((box,),(seam,),axes,travel))
        self.assertIsNone(sweep._crossing((box,),(seam,),axes,travel,.01))
        self.assertIsNotNone(sweep._crossing((box,),(curb,),axes,travel,.01))

    def test_rolling_brakes_first_landing_only_when_enabled(self):
        from jin_netease_lib.step import Frame, ZERO
        self.scene.solid.add((0,0,0))
        b = self.create('box',(.5,1.1,.5))
        shape = self.world.policy.shapes[b.kind]
        boxes = shape.colliders(b.phys.pos,b.phys.rotation)
        def landing(**opts):
            b.configure(**opts)
            frame = Frame(self.world,0,.05,self.world.policy)
            frame.settings.resolve(b)
            return frame.limit(b,boxes,boxes[0].center,(5.,-4.,0.),ZERO)
        v,w = landing(rolling_contact=False)
        self.assertEqual((v[0],w), (5.,ZERO))
        v,w = landing(rolling_contact=True)
        self.assertTrue(0. < v[0] < 5.)
        self.assertLess(w[2],0.)
        self.assertEqual(landing(contact_torque=False)[1],ZERO)
        self.assertEqual(landing(contact_torque=True, lock_rotation=(False,False,True))[1],ZERO)

    def test_world_joint_and_support_loss(self):
        class Joints(object):
            active = False
            def CreateFixedJoint(self, a, b, p, q):
                self.active = True
                return 0
            def GetJointFrames(self, key):
                return {'active': True} if self.active else None
            def DestroyJoint(self, key):
                self.active = False
                return True
        b = self.create()
        joints = self.scene.actors[0] = Joints()
        self.scene.solid.add((0, 2, 0))
        j = self.world.attach_to_block(b, (0, 2, 0), (.5, 3., .5), (0, 1, 0))
        self.assertTrue(b.anchored and joints.active)
        self.assertFalse(b.apply_impulse_at_center((1., 0., 0.)))
        j.configure(False)
        self.assertFalse(b.anchored or joints.active)
        j.configure(True)
        self.scene.solid.clear()
        self.scene.GetEntitiesInSquareArea = lambda *a: ['box']
        self.tick()
        self.assertFalse(b.anchored or joints.active)
        self.assertNotIn(j, self.world.joints)

    def test_invalid_support_and_failed_joint_leave_no_handles(self):
        b = self.create()
        self.scene.actors[0] = object()
        self.assertRaises(ValueError, self.world.attach_to_block, b, (0, 2, 0), (.5, 3., .5), (0, 1, 0))
        self.assertFalse(self.world.joints)
