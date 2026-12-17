// HLSL (Shader Model 4.0, D3DCompiler: Direct3D 10 graphics too) port of mac/Sources/AmadeusDMX/Render/Shaders.swift: what every stage
// shader shares. ShaderLibrary.cs pastes this file in place of `#include "Common.hlsli"`.
//
// World: x across the stage, y towards the audience, z up (metres), like the engine.
// Everything renders into an HDR target; light (beams, lasers, spots, flares, the LED wall) adds up there,
// then bloom and an ACES tone curve make the final picture.
//
// Bindings (Metal → Direct3D 11):
//   Uniforms        buffer(1)  → cbuffer b0 (vertex and pixel)
//   the wall's on   buffer(3)  → cbuffer b1 (pixel; WallParams is WallSource.hlsl's)
//   BlurParams      (MPS blur) → cbuffer b2 (pixel)
//   instances       buffer(2)  → per-instance vertex data in input slot 1 (INSTANCE0.., one float4 each; Direct3D 10's
//                                vertex shaders can't read a StructuredBuffer)
//   textures        texture(n) → Texture2D tn (pixel), sampler s0: linear, clamp to edge
//   gobo beams and decals need their instance in the pixel shader too: the vertex shader passes it on unchanged
//   (nointerpolation); the gobo pictures are a Texture2DArray at t1 (Metal's texture(0))
// Matrices are column_major (the C# side stores Swift's column-major float4x4), multiplied mul(M, v) like Metal's M * v.
// Keep the structs in step with Render/GPUTypes.cs (RenderTests compares the sizes).

cbuffer Uniforms : register(b0)
{
    column_major float4x4 viewProj;
    float4 camPos;      // xyz
    float4 camRight;    // xyz
    float4 camUp;       // xyz
    float4 params;      // x time, y haze, z exposure, w room bounce strength
    float4 ambient;     // rgb: the colour the rig throws around the room; w: work light (rig preview)
};

cbuffer WallOn : register(b1)
{
    float4 wallOn;      // x: the wall's level (light; 0 without a show on a rig with one); y: its aspect
};

cbuffer BlurParams : register(b2)
{
    float4 blurStep;    // xy one texel along the pass's direction (uv), z sigma (texels)
};

struct BeamInstance { float4 apexLen : INSTANCE0; float4 dirRadius : INSTANCE1; float4 colorIntensity : INSTANCE2; float4 extra : INSTANCE3; };  // extra.x = lens radius, y = reference radius (BeamLight)
struct SpriteInstance { float4 centerSize : INSTANCE0; float4 colorIntensity : INSTANCE1; float4 extra : INSTANCE2; };              // extra.x = hardness
struct DecalInstance { float4 centerRadius : INSTANCE0; float4 normal : INSTANCE1; float4 colorIntensity : INSTANCE2; };
struct LineInstance { float4 p0Width : INSTANCE0; float4 p1 : INSTANCE1; float4 colorIntensity : INSTANCE2; };
// gobos (GoboBeam.hlsl, GoboDecal.hlsl). wheel: x the picture (texture slice; -1: the open hole), y the next one on the
// wheel, z how far the wheel has turned towards it (0..1), w the lens radius; axis: xyz the picture's x direction
// across the beam, w its rotation; layer: what lies over the gobo: x a second wheel's picture (-1: none, -2: one
// without a picture), y how far that wheel has scrolled (in gobos), z an animation wheel in front 0/1, w its angle
struct GoboBeamInstance { float4 apexLen : INSTANCE0; float4 dirRadius : INSTANCE1; float4 colorIntensity : INSTANCE2; float4 wheel : INSTANCE3;
                          float4 axis : INSTANCE4; float4 layer : INSTANCE5; };
struct GoboDecalInstance { float4 centerRadius : INSTANCE0; float4 normal : INSTANCE1; float4 colorIntensity : INSTANCE2; float4 apexLen : INSTANCE3;
                           float4 dirK : INSTANCE4; float4 wheel : INSTANCE5; float4 axis : INSTANCE6; float4 layer : INSTANCE7; };

SamplerState smp : register(s0);

static const float2 QUAD[6] = { float2(-1, -1), float2(1, -1), float2(1, 1), float2(-1, -1), float2(1, 1), float2(-1, 1) };

float4 project(float3 world) { return mul(viewProj, float4(world, 1)); }

// invalid values (NaN, inf) become 0: one bad pixel would otherwise show black and the bloom would smear it
// (by their bits: the compiler may fold isnan() away)
float3 clean(float3 c)
{
    bool3 bad = (asuint(c) & 0x7F800000u) == 0x7F800000u;
    return bad ? float3(0, 0, 0) : c;
}

struct QuadOut
{
    float4 pos : SV_Position;
    float2 uv : TEXCOORD0;
    float4 color : COLOR0;
    float hard : TEXCOORD1;
};

struct FSOut
{
    float4 pos : SV_Position;
    float2 uv : TEXCOORD0;
};

// ---------------------------------------------------------------- gobos (GoboBeam.hlsl, GoboDecal.hlsl)
// Every hole of a gobo throws its own shaft of light: the gobo picture (turned in its slot, sliding on its wheel) is
// the beam's cross-section at every distance. The pictures are the slices of a Texture2DArray, light where light
// passes.

static const float WHEEL_PITCH = 2.3;   // from one gobo to the next on the wheel, in gobo radii

float3 gobo_light(Texture2DArray<float4> pics, float2 p, float slot, float lod)
{
    float r = length(p);
    if (r >= 1.0) return float3(0, 0, 0);
    float edge = 1.0 - smoothstep(0.94, 1.0, r);
    if (slot < 0.0) return float3(edge, edge, edge);
    return pics.SampleLevel(smp, float3(p.x * 0.5 + 0.5, 0.5 - p.y * 0.5, floor(slot)), lod).rgb * edge;
}

// the light the gobo lets through at q (the aperture, radius 1): the picture in it and the next one sliding in
float3 gobo_at(Texture2DArray<float4> pics, float2 q, float4 wheel, float rot, float lod)
{
    float c = cos(rot), s = sin(rot);
    float off = wheel.z * WHEEL_PITCH;
    float2 pa = q + float2(off, 0), pb = q + float2(off - WHEEL_PITCH, 0);
    pa = float2(c * pa.x + s * pa.y, -s * pa.x + c * pa.y);
    pb = float2(c * pb.x + s * pb.y, -s * pb.x + c * pb.y);
    float3 next = float3(0, 0, 0);
    if (wheel.z > 0.0) next = gobo_light(pics, pb, wheel.y, lod);
    return gobo_light(pics, pa, wheel.x, lod) + next;
}

// a second wheel's gobo without a picture: an even breakup, holes of light between soft leaves
float breakup(float2 p)
{
    float v = sin(p.x * 7.1 + sin(p.y * 4.3) * 1.7) * cos(p.y * 6.3 + sin(p.x * 3.7) * 1.4);
    return smoothstep(-0.15, 0.35, v);
}

// an animation wheel: a big disc of radial slits turning below the gate, its slits running across the beam (rising
// flames, water): the light it lets through at q
float animation_at(float2 q, float angle)
{
    float2 c = q + float2(0.0, 2.4);   // (the disc's middle, well off the beam)
    float a = atan2(c.y, c.x) + angle, r = length(c);
    float s = sin(a * 34.0 + sin(r * 5.0 + a * 3.0) * 2.2);
    return lerp(0.18, 1.0, smoothstep(-0.25, 0.45, s));
}

// what lies over the gobo (layer): a second wheel's gobo (scrolling), an animation wheel; 1 where nothing is
float3 gobo_layers(Texture2DArray<float4> pics, float2 q, float4 layer, float lod)
{
    float3 m = float3(1, 1, 1);
    if (layer.x > -1.5)   // the second wheel: its picture slides by as the wheel scrolls
    {
        float2 p = q + float2((frac(layer.y + 0.5) - 0.5) * WHEEL_PITCH, 0.0);
        float edge = 1.0 - smoothstep(0.94, 1.0, length(p));
        m *= layer.x >= 0.0 ? max(gobo_light(pics, p, layer.x, lod), (1.0 - edge).xxx) : lerp(1.0, breakup(p), edge).xxx;
    }
    if (layer.z > 0.5) m *= animation_at(q, layer.w);
    return m;
}

float3 beam_axis(float3 axis, float3 d) { return normalize(axis - d * dot(axis, d) + float3(1e-6, 0, 0)); }

// the instance, unchanged for every pixel (the pixel shader marches through the beam with it)
struct GoboBeamOut
{
    float4 pos : SV_Position;
    float3 world : TEXCOORD0;
    nointerpolation float4 apexLen : TEXCOORD1;
    nointerpolation float4 dirRadius : TEXCOORD2;
    nointerpolation float4 colorIntensity : TEXCOORD3;
    nointerpolation float4 wheel : TEXCOORD4;
    nointerpolation float4 axis : TEXCOORD5;
    nointerpolation float4 layer : TEXCOORD6;
};

struct GoboDecalOut
{
    float4 pos : SV_Position;
    float3 world : TEXCOORD0;
    nointerpolation float4 colorIntensity : TEXCOORD1;
    nointerpolation float4 apexLen : TEXCOORD2;
    nointerpolation float4 dirK : TEXCOORD3;
    nointerpolation float4 wheel : TEXCOORD4;
    nointerpolation float4 axis : TEXCOORD5;
    nointerpolation float4 layer : TEXCOORD6;
};
