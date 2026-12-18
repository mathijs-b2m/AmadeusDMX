// SF Symbols (the Mac app's icons) → Segoe Fluent Icons glyphs (Windows 11; Segoe MDL2 Assets on Windows 10 has
// the same code points). Views keep the Mac's symbol names, so a ported view reads like its Swift; a name that
// isn't here yet shows a neutral glyph (add it here). A one-character string is taken as a glyph itself.
namespace AmadeusDMX;

public static class Symbols
{
    public const string Unknown = "";

    static readonly Dictionary<string, string> Map = new()
    {
        // pages and the show's state
        ["sparkles.tv"] = "", ["square.split.bottomrightquarter"] = "", ["light.overhead.right"] = "",
        ["light.overhead.right.fill"] = "", ["terminal"] = "", ["gearshape"] = "",
        ["stop.circle"] = "", ["hourglass"] = "", ["dot.radiowaves.left.and.right"] = "",
        ["dot.radiowaves.left.and.right.slash"] = "", ["antenna.radiowaves.left.and.right"] = "",
        ["waveform"] = "", ["waveform.path"] = "", ["play.circle"] = "", ["eye"] = "", ["eye.slash"] = "",
        ["exclamationmark.triangle"] = "", ["exclamationmark.triangle.fill"] = "", ["exclamationmark.octagon.fill"] = "",
        ["exclamationmark.shield"] = "", ["xmark.octagon.fill"] = "",
        // modes and the toolbar
        ["cube.transparent"] = "", ["light.beacon.max"] = "", ["square.stack.3d.up"] = "",
        ["square.stack.3d.up.slash"] = "", ["list.bullet.rectangle"] = "", ["sparkles"] = "", ["flame"] = "\uE945",
        ["play.fill"] = "", ["stop.fill"] = "", ["pause.fill"] = "", ["sidebar.trailing"] = "",
        ["laptopcomputer"] = "", ["laptopcomputer.and.arrow.down"] = "", ["music.note"] = "",
        ["music.note.list"] = "", ["music.quarternote.3"] = "", ["music.mic"] = "",
        ["sun.max"] = "", ["sun.max.trianglebadge.exclamationmark.fill"] = "",
        ["cable.connector"] = "", ["cable.connector.slash"] = "", ["shippingbox"] = "", ["shippingbox.fill"] = "",
        ["link.circle.fill"] = "", ["link"] = "\uE71B", ["link.badge.plus"] = "\uE71B", ["square.on.square.dashed"] = "\uE8C8",
        // common actions
        ["plus"] = "", ["plus.circle"] = "\uECC8", ["minus"] = "", ["minus.circle"] = "", ["minus.circle.fill"] = "",
        ["checkmark"] = "", ["checkmark.circle"] = "", ["checkmark.circle.fill"] = "", ["checkmark.seal.fill"] = "",
        ["checklist"] = "", ["xmark.circle.fill"] = "", ["trash"] = "", ["pencil"] = "",
        ["folder"] = "", ["printer"] = "", ["magnifyingglass"] = "", ["key"] = "", ["key.fill"] = "",
        ["calendar"] = "\uE787", ["slider.horizontal.below.rectangle"] = "\uE9E9", ["clock"] = "", ["info.circle"] = "", ["doc.on.doc"] = "", ["doc.text"] = "", ["doc.badge.arrow.up"] = "\uE8B5", ["doc"] = "\uE8A5", ["doc.richtext"] = "\uE8A5", ["ruler"] = "\uED5E",
        ["questionmark.circle.fill"] = "\uE9CE",
        ["plus.square.on.square"] = "", ["arrow.counterclockwise"] = "", ["arrow.triangle.2.circlepath"] = "",
        ["arrow.down.circle"] = "", ["arrow.up.circle"] = "", ["arrow.down.to.line"] = "", ["arrow.up.to.line"] = "",
        ["arrow.right"] = "", ["arrow.up.right"] = "", ["arrow.down.right"] = "", ["arrow.left.and.right"] = "",
        ["arrow.left"] = "\uE72B", ["arrow.uturn.down"] = "\uE7A7", ["arrow.left.arrow.right"] = "\uE8AB", ["scope"] = "\uE81D",
        ["arrow.up.and.down.and.arrow.left.and.right"] = "", ["rotate.right"] = "",
        ["chevron.down"] = "", ["chevron.left"] = "", ["chevron.right"] = "",
        ["pin.fill"] = "", ["cursorarrow"] = "", ["hand.draw"] = "", ["hand.raised.fill"] = "",
        ["wand.and.stars"] = "", ["slider.horizontal.3"] = "", ["slider.vertical.3"] = "",
        ["line.3.horizontal"] = "", ["list.bullet"] = "", ["list.number"] = "", ["textformat.size"] = "",
        ["puzzlepiece.extension"] = "", ["puzzlepiece.extension.fill"] = "",
        // the show
        ["bolt.fill"] = "", ["lightbulb.fill"] = "", ["lightbulb.max"] = "", ["light.strip.2"] = "",
        ["rectangle.split.3x1"] = "\uE8A9", ["light.panel"] = "", ["light.recessed"] = "", ["cloud.fog"] = "", ["cloud.fog.fill"] = "", ["timer"] = "", ["metronome"] = "\uE916", ["externaldrive.badge.checkmark"] = "\uE74E", ["repeat"] = "", ["moon.stars"] = "",
        ["moon.haze"] = "\uE708", ["wind"] = "", ["moon.zzz"] = "", ["person.2"] = "", ["person.3"] = "", ["person.3.fill"] = "",
        ["person.3.sequence"] = "", ["figure.dance"] = "", ["figure.run"] = "", ["figure.walk.motion"] = "", ["video"] = "", ["figure.walk"] = "",
        ["film.stack"] = "", ["chart.bar"] = "", ["building.2"] = "", ["building.columns"] = "",
        ["square.grid.2x2"] = "", ["square.grid.3x3"] = "", ["squareshape.split.3x3"] = "",
        ["square.3.layers.3d.down.right"] = "", ["rectangle.stack"] = "", ["rectangle.dashed"] = "",
        ["square.dashed"] = "", ["rectangle.portrait"] = "", ["rectangle.slash"] = "", ["square.grid.3x2"] = "\uF0E2", ["rectangle.on.rectangle"] = "\uE8A7",
        ["circle.dashed"] = "", ["circle.dotted"] = "", ["circle.fill"] = "", ["largecircle.fill.circle"] = "",
        ["triangle"] = "\uEDDB", ["barcode"] = "\uE8EF", ["mountain.2"] = "\uE9D2", ["pawprint"] = "\uE7FC", ["circle.circle"] = "\uECCB", ["circle.hexagongrid"] = "", ["line.diagonal"] = "", ["thermometer.medium"] = "", ["id.1"] = "",
        ["id.2"] = "",
        // the show page (knobs, genres, camera presets, LED wall)
        ["tv"] = "\uE7F4", ["paintpalette"] = "\uE790", ["bolt"] = "\uE945", ["cloud"] = "\uE753", ["guitars"] = "\uE8D6",
        ["airplane"] = "\uE709", ["headphones"] = "\uE7F6", ["gamecontroller"] = "\uE7FC", ["circle"] = "\uEA3A",
        // the Set page, the wizard
        ["rays"] = "\uE945", ["lightbulb"] = "\uEA80", ["heart"] = "\uEB51",
        // the rig editor
        ["lamp.floor"] = "\uEA80", ["capsule.portrait"] = "", ["square"] = "\uE739", ["star.circle"] = "\uE734", ["star.circle.fill"] = "\uE735",
        // the groups panel
        ["star"] = "\uE734", ["star.fill"] = "\uE735", ["square.3.layers.3d"] = "\uE81E",
        // the rig editor's group table
        ["plus.rectangle.on.rectangle"] = "\uE8C8", ["ellipsis.circle"] = "\uE712",
    };

    public static string Glyph(string symbol) =>
        symbol.Length == 1 ? symbol : Map.TryGetValue(symbol, out var g) ? g : Unknown;
}
