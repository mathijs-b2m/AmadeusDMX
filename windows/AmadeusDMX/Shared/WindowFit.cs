// Opening a window at its size without running off a small screen. AppWindow sizes are physical pixels, so a size
// in DIP is scaled by the display's DPI, then kept inside the work area (the screen minus the taskbar) of the display
// the window opens on, and centred there. macOS does this by itself (SwiftUI's defaultSize); Windows doesn't: a
// 1440×900 window on a 1366×768 laptop at 125% opened 1800×1125 pixels, its lower controls off the screen.
using Microsoft.UI.Windowing;
using Windows.Graphics;

namespace AmadeusDMX;

public static class WindowFit
{
    /// The display's scale for this window (1 at 96 DPI, 1.5 at 150%).
    public static double Scale(Window window) => GetDpiForWindow(WinRT.Interop.WindowNative.GetWindowHandle(window)) / 96.0;

    /// Size the window to `width`×`height` DIP, or the whole work area where that doesn't fit, centred in it.
    /// `minWidth`/`minHeight` (DIP): how small the user can make it, never more than the screen has. True when the
    /// window had to be made smaller than asked.
    public static bool Open(Window window, double width, double height, double minWidth = 0, double minHeight = 0)
    {
        var scale = Scale(window);
        var area = DisplayArea.GetFromWindowId(window.AppWindow.Id, DisplayAreaFallback.Nearest).WorkArea;
        int w = (int)(width * scale), h = (int)(height * scale);
        var shrunk = w > area.Width || h > area.Height;
        w = Math.Min(w, area.Width);
        h = Math.Min(h, area.Height);
        window.AppWindow.MoveAndResize(new RectInt32(area.X + (area.Width - w) / 2, area.Y + (area.Height - h) / 2, w, h));
        if (window.AppWindow.Presenter is OverlappedPresenter p)
        {
            if (minWidth > 0) p.PreferredMinimumWidth = Math.Min((int)(minWidth * scale), area.Width);
            if (minHeight > 0) p.PreferredMinimumHeight = Math.Min((int)(minHeight * scale), area.Height);
        }
        return shrunk;
    }

    [System.Runtime.InteropServices.DllImport("user32.dll")]
    static extern uint GetDpiForWindow(IntPtr hwnd);
}
