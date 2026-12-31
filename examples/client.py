# -*- coding: utf-8 -*-
"""Call from a registered client system. No server physics or automatic event binding."""
from jin_netease_lib.lighting import Daylight, Lighting, Profile


class Lamp(object):
    def __init__(self, api):
        factory = api.GetEngineCompFactory()
        level = api.GetLevelId()
        daylight = Daylight(factory.CreateTime(level), factory.CreateBlockInfo(level), factory.CreateGame(level))
        self.scene = Lighting(api, daylight=daylight)
        self.scene.select_backend('OpenGL')
        self.profile = Profile(radius=3., level=.55, volume=.04, duration=.25, color=0xffb750, flicker=True)

    def frame(self, eye, center, now):
        if center is not None:
            self.scene.add(self.profile, center, eye, now, owner='lamp')
        else:
            self.scene.stop('lamp')
        self.scene.render(eye, now)

    def shutdown(self):
        self.scene.clear()
