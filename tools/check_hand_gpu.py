"""Exercise the CSS math on a real OpenGL context, not the game or ShaderSDK."""
import moderngl

from dragon_hand import shader
from held_effects import Profile


def check_css(ctx, marker):
    css = shader('demo:probe', marker)
    # Stub the engine's type predicates, not the shader's color/alpha calculations.
    body = css[css.index('void JinHand'):css.rindex('    }')].replace('str_hash("demo:probe")', '17')
    program = ctx.program(vertex_shader="""#version 330
    out vec2 uv;
    void main(){
        uv = vec2(gl_VertexID == 1 ? 2.0 : 0.0, gl_VertexID == 2 ? 2.0 : 0.0);
        gl_Position = vec4(uv*2.-1., 0., 1.);
    }""", fragment_shader="""#version 330
    struct StandardSurfaceOutput {vec3 Albedo; float Alpha;};
    uniform int kind;
    uniform float JinHandTime;
    in vec2 uv;
    out vec4 color;
    int getItemType(){return kind;}
    """ + body + """
    void main(){
        StandardSurfaceOutput s = StandardSurfaceOutput(vec3(0.,0.,1.),1.);
        JinHand(uv,vec3(0.),s);
        color=vec4(s.Albedo,s.Alpha);
    }""")
    target = ctx.simple_framebuffer((64, 128), components=4)
    target.use()
    vao = ctx.vertex_array(program, [])
    def draw(kind, time):
        program['kind'] = kind
        if not marker:
            program['JinHandTime'] = time
        vao.render(vertices=3)
        return target.read(components=4)
    assert draw(16, .01) == bytes((0, 0, 255, 255)) * 8192
    a = draw(17, .01)
    if marker:
        assert a == bytes((255, 0, 255, 255)) * 8192
    else:
        assert 0 < sum(alpha > 0 for alpha in a[3::4]) < 4096
        assert a != draw(17, .05)
        assert 255 in a[0::4] or max(a[0::4]) > 220
    vao.release()
    target.release()
    program.release()


def check_gl(ctx, profile):
    vertex, fragment = profile.shaders()
    def source(code):
        return '\n'.join(line for line in code.splitlines() if not line.startswith('#include'))
    vertex = """#version 330
    #define POS4 vec4
    #define varying out
    out vec2 uv;
    in vec2 TEXCOORD_0;
    uniform float TIME;
    const mat4 WORLDVIEW = mat4(1.);
    const mat4 WORLDVIEWPROJ = mat4(1.), PROJ = mat4(1.);
    void getEntitySpacePositionAndNormal(out vec4 p,out vec4 n) { p=vec4(0,0,0,1); n=p; }
    """ + source(vertex)
    fragment = """#version 330
    #define LAYOUT_BINDING(n)
    #define varying in
    #define texture2D texture
    #define gl_FragColor result
    out vec4 result;
    in vec2 uv;
    """ + source(fragment)
    program = ctx.program(vertex_shader=vertex, fragment_shader=fragment)
    program.release()


if __name__ == '__main__':
    ctx = moderngl.create_standalone_context(require=330)
    for marker in (True, False):
        check_css(ctx, marker)
    check_gl(ctx, Profile(15, .5, .048))
    check_gl(ctx, Profile(15, .5, .048, plume=True))
    check_gl(ctx, Profile(10, .75, .02, batch=3, drag=2.2, radial=(1, 3), direction=((-1,0,-1),(1,1,1))))
    print('PASS: CSS controls and two GL shader variants on', ctx.info['GL_RENDERER'])
