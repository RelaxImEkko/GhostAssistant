// Windowed bootstrap for the offline release. The compiled catalog pins every file.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("Реплика")]
[assembly: AssemblyProduct("Реплика")]
[assembly: AssemblyVersion("0.6.2.0")]

internal class Launcher {
    static readonly string Root = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Replika");
    static readonly byte[] Buffer = new byte[1024 * 1024];

    static string Hex(byte[] value) {
        return BitConverter.ToString(value).Replace("-", "").ToLowerInvariant();
    }

    static string Cache(string group, string[] records) {
        string part = string.Join("\n", records.Where(x => x.StartsWith(group + "\t")));
        using (var sha = SHA256.Create()) {
            string key = Hex(sha.ComputeHash(Encoding.UTF8.GetBytes(part))).Substring(0, 20);
            return Path.Combine(Root, group, key);
        }
    }

    static void Unpack(ZipArchive zip, string[] rows, string runtime, string resources) {
        long total = rows.Sum(row => long.Parse(row.Split('\t')[2]));
        long done = 0;
        using (var window = new Form()) {
            window.Text = "Реплика";
            window.StartPosition = FormStartPosition.CenterScreen;
            window.FormBorderStyle = FormBorderStyle.FixedDialog;
            window.ClientSize = new Size(440, 130);
            window.MaximizeBox = false;
            window.MinimizeBox = false;
            window.BackColor = Color.FromArgb(48, 48, 48);
            window.ForeColor = Color.FromArgb(228, 236, 248);
            window.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            var heading = new Label { Text = "Подготовка приложения", AutoSize = true,
                Font = new Font("Segoe UI", 13, FontStyle.Bold), Location = new Point(20, 14) };
            var bar = new ProgressBar { Location = new Point(24, 58), Size = new Size(392, 10), Maximum = 1000 };
            var note = new Label { AutoSize = true, Font = new Font("Segoe UI", 9),
                Location = new Point(20, 83), ForeColor = Color.FromArgb(150, 223, 204) };
            window.Controls.AddRange(new Control[] { heading, bar, note });
            bool cancelled = false;
            window.FormClosed += delegate { cancelled = true; };
            var tick = Stopwatch.StartNew();
            foreach (var row in rows) {
                var fields = row.Split('\t');
                string name = fields[0] + "/" + fields[1];
                string folder = fields[0] == "resources" ? resources : runtime;
                string file = Path.GetFullPath(Path.Combine(folder, fields[1]));
                if (!file.StartsWith(folder + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException();
                var size = long.Parse(fields[2]);
                var info = new FileInfo(file);
                if (info.Exists && info.Length == size &&
                    info.LastWriteTimeUtc <= File.GetLastWriteTimeUtc(Path.Combine(folder, ".ready"))) {
                    done += size;
                    continue;
                }
                if (!window.Visible) {
                    note.Text = "Готовлю модели и файлы для автономной работы…";
                    window.Show();
                    Application.DoEvents();
                }
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                string temp = file + ".partial";
                try {
                    var entry = zip.GetEntry(name);
                    if (entry == null || entry.Length != size) throw new InvalidDataException(name);
                    using (var src = entry.Open())
                    using (var dst = new FileStream(temp, FileMode.Create, FileAccess.Write, FileShare.None))
                    using (var hash = new SHA256Cng()) {
                        int n;
                        while ((n = src.Read(Buffer, 0, Buffer.Length)) > 0) {
                            hash.TransformBlock(Buffer, 0, n, null, 0);
                            dst.Write(Buffer, 0, n);
                            done += n;
                            if (tick.ElapsedMilliseconds >= 75) {
                                bar.Value = (int)(done * bar.Maximum / total);
                                note.Text = String.Format("Подготовлено {0:N0} из {1:N0} МБ", done >> 20, total >> 20);
                                Application.DoEvents();
                                tick.Restart();
                            }
                            if (cancelled) throw new OperationCanceledException();
                        }
                        hash.TransformFinalBlock(Buffer, 0, 0);
                        if (dst.Length != size || Hex(hash.Hash) != fields[3])
                            throw new InvalidDataException("Проверка файла не пройдена. " + name);
                    }
                    if (File.Exists(file)) File.Replace(temp, file, null);
                    else File.Move(temp, file);
                }
                finally { if (File.Exists(temp)) File.Delete(temp); }
            }
            if (window.Visible) {
                foreach (string folder in new [] { runtime, resources })
                    File.WriteAllText(Path.Combine(folder, ".ready"), "0.6.2");
            }
        }
    }

    // The full set of weights exceeds the Windows executable size limit.
    // Reuse the optional offline vision model without copying it into the launcher.
    static string VisionFolder(string package) {
        string home = Environment.GetEnvironmentVariable("INTERVIEW_HOME") ?? @"D:\InterviewAssistant";
        var locations = new [] {
            Environment.GetEnvironmentVariable("REPLIKA_VISION_HOME"),
            Path.Combine(Path.GetDirectoryName(Path.GetFullPath(package)), "models"),
            Path.Combine(home, "models")
        };
        return locations.FirstOrDefault(folder => !String.IsNullOrEmpty(folder)
            && File.Exists(Path.Combine(folder, "Qwen3VL-2B-Instruct-Q4_K_M.gguf"))
            && File.Exists(Path.Combine(folder, "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf")));
    }

    [STAThread]
    static void Main() {
        Application.EnableVisualStyles();
        try {
            string[] rows;
            using (var reader = new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("Catalog")))
                rows = reader.ReadToEnd().Split(new [] {'\n'}, StringSplitOptions.RemoveEmptyEntries);
            string runtime = Cache("runtime", rows);
            string resources = Cache("resources", rows);
            using (var gate = new Mutex(false, @"Local\Replika.Prepare.05")) {
                try { if (!gate.WaitOne(0)) return; } catch (AbandonedMutexException) { }
                try {
#if QUICK_START
                    // The desktop shortcut reads the full package as data to avoid
                    // starting a multi-gigabyte executable on every launch.
                    string package = Environment.GetCommandLineArgs().Skip(1).SingleOrDefault();
                    if (String.IsNullOrEmpty(package) || !File.Exists(package))
                        throw new FileNotFoundException("Не найден файл сборки. Проверьте путь в ярлыке.", package);
#else
                    string package = Application.ExecutablePath;
#endif
                    using (var file = File.OpenRead(package))
                    using (var zip = new ZipArchive(file, ZipArchiveMode.Read))
                        Unpack(zip, rows, runtime, resources);
                    var start = new ProcessStartInfo(Path.Combine(runtime, "Replika.exe"));
                    start.WorkingDirectory = runtime;
                    start.UseShellExecute = false;
                    start.CreateNoWindow = true;
                    start.EnvironmentVariables["INTERVIEW_HOME"] = resources;
                    start.EnvironmentVariables["REPLIKA_PACKAGE_MODELS"] =
                        Path.Combine(Path.GetDirectoryName(Path.GetFullPath(package)), "models");
                    if (String.IsNullOrEmpty(Environment.GetEnvironmentVariable("REPLIKA_MODEL_DIR")))
                        start.EnvironmentVariables["REPLIKA_MODEL_DIR"] = Path.Combine(
                            Environment.GetEnvironmentVariable("INTERVIEW_HOME") ?? @"D:\InterviewAssistant", "models");
                    string vision = VisionFolder(package);
                    if (vision != null) start.EnvironmentVariables["REPLIKA_VISION_HOME"] = Path.GetFullPath(vision);
                    Process.Start(start);
                } finally { gate.ReleaseMutex(); }
            }
        } catch (OperationCanceledException) { }
        catch (Exception ex) {
            MessageBox.Show("Не удалось запустить приложение.\n\n" + ex.Message +
                "\n\nПроверьте свободное место и доступ к папке\n" + Root,
                "Реплика", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
