// What went wrong, kept: an app that dies before its window shows leaves only a code in Windows' event log.
namespace AmadeusKit;

public static class CrashLog
{
    /// %LOCALAPPDATA%\<app>\logs\crash.log (the newest at the end).
    public static string FileFor(string app) =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), app, "logs", "crash.log");

    public static void Write(string app, Exception e, string where)
    {
        try
        {
            var file = FileFor(app);
            Directory.CreateDirectory(Path.GetDirectoryName(file)!);
            File.AppendAllText(file, $"{DateTime.Now:yyyy-MM-dd HH:mm:ss} {where}\n{e}\n\n");
        }
        catch (Exception x) when (x is IOException or UnauthorizedAccessException) { }
    }

    /// The last lines of a log kept here (crash.log, packs.log), when it was written in the last day.
    public static IReadOnlyList<string> Recent(string app, string name, int lines = 12)
    {
        try
        {
            var file = Path.Combine(Path.GetDirectoryName(FileFor(app))!, name);
            if (!File.Exists(file) || DateTime.Now - File.GetLastWriteTime(file) > TimeSpan.FromDays(1)) return [];
            return File.ReadLines(file).Where(l => l.Trim().Length > 0).TakeLast(lines).ToList();
        }
        catch (Exception x) when (x is IOException or UnauthorizedAccessException) { return []; }
    }

    /// A log of its own beside the crash log (logs\name), replaced each time.
    public static void Save(string app, string name, IEnumerable<string> lines)
    {
        try
        {
            var file = Path.Combine(Path.GetDirectoryName(FileFor(app))!, name);
            Directory.CreateDirectory(Path.GetDirectoryName(file)!);
            File.WriteAllLines(file, lines);
        }
        catch (Exception x) when (x is IOException or UnauthorizedAccessException) { }
    }
}
