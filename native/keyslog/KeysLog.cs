// keysdetc-keys - visible, consent-based V3 keylogger and embedded agent supervisor.
// Build:  packaging\build.ps1
// Run:    keysdetc-keys.exe --supervisor [--no-tray]
// Status: keysdetc-keys.exe --status   Stop: keysdetc-keys.exe --stop
using System;
using System.Diagnostics;
using System.Drawing;
using System.Collections.Generic;
using System.Collections.Concurrent;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class KeysLog
{
    private const int WH_KEYBOARD_LL = 13;
    private const int WM_KEYDOWN = 0x0100, WM_KEYUP = 0x0101;
    private const int WM_SYSKEYDOWN = 0x0104, WM_SYSKEYUP = 0x0105;
    private const int WM_TIMER = 0x0113;
    private const int WM_APP = 0x8000, WM_APP_STOP = WM_APP + 1;
    private const uint LLKHF_EXTENDED = 0x01, LLKHF_INJECTED = 0x10;
    private const int VK_SHIFT = 0x10, VK_LSHIFT = 0xA0, VK_RSHIFT = 0xA1;
    private const int VK_CAPITAL = 0x14, VK_RETURN = 0x0D, VK_PACKET = 0xE7;

    private const int RehookMs = 60000;    // IMEs swallow keys; stay newest-first
    private const int FlushMs = 15000;
    private const int FlushChars = 400;

    private delegate IntPtr HookProc(int nCode, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern IntPtr SetWindowsHookEx(int idHook, HookProc lpfn, IntPtr hMod, uint dwThreadId);
    [DllImport("user32.dll")]
    private static extern bool UnhookWindowsHookEx(IntPtr hhk);
    [DllImport("user32.dll")]
    private static extern IntPtr CallNextHookEx(IntPtr hhk, int nCode, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")]
    private static extern int GetMessage(out MSG lpMsg, IntPtr hWnd, uint wMsgFilterMin, uint wMsgFilterMax);
    [DllImport("user32.dll")]
    private static extern bool TranslateMessage(ref MSG lpMsg);
    [DllImport("user32.dll")]
    private static extern IntPtr DispatchMessage(ref MSG lpMsg);
    [DllImport("user32.dll")]
    private static extern bool PostThreadMessage(uint idThread, uint msg, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")]
    private static extern UIntPtr SetTimer(IntPtr hWnd, UIntPtr nIDEvent, uint uElapse, IntPtr lpTimerFunc);
    [DllImport("kernel32.dll")]
    private static extern uint GetCurrentThreadId();
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr GetModuleHandle(string lpModuleName);
    [DllImport("user32.dll")]
    private static extern short GetAsyncKeyState(int vKey);
    [DllImport("user32.dll")]
    private static extern int ToUnicodeEx(uint wVirtKey, uint wScan, byte[] lpKeyState,
        StringBuilder pwszBuff, int cchBuff, uint wFlags, IntPtr dwhkl);
    [DllImport("user32.dll")]
    private static extern uint MapVirtualKey(uint uCode, uint uMapType);
    [DllImport("user32.dll")]
    private static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);
    [DllImport("user32.dll")]
    private static extern IntPtr GetKeyboardLayout(uint idThread);

    [StructLayout(LayoutKind.Sequential)]
    private struct MSG
    {
        public IntPtr hwnd;
        public uint message;
        public IntPtr wParam;
        public IntPtr lParam;
        public uint time;
        public int ptX, ptY;
    }

    private struct RawEvent
    {
        public long Tick;
        public int Vk;
        public int Scan;
        public int Flags;
        public int Message;

        public RawEvent(long tick, int vk, int scan, int flags, int message)
        {
            Tick = tick;
            Vk = vk;
            Scan = scan;
            Flags = flags;
            Message = message;
        }
    }

    private static readonly string[] Special = new string[256];
    private static readonly EventWaitHandle Stop =
        new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\KeySDetcKeysStop");
    private static readonly EventWaitHandle DeleteRequest =
        new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\KeySDetcKeysDelete");
    private static readonly EventWaitHandle DeleteDone =
        new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\KeySDetcKeysDeleteDone");
    private static readonly EventWaitHandle AgentPause =
        new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\KeySDetcAgentPause");
    private static readonly EventWaitHandle PausedState =
        new EventWaitHandle(false, EventResetMode.ManualReset, @"Local\KeySDetcKeysPaused");
    private static readonly object _sync = new object();
    private static readonly StringBuilder _buf = new StringBuilder();
    private static readonly Dictionary<int, long> _studyDown = new Dictionary<int, long>();
    private static readonly List<long[]> _studyRows = new List<long[]>();
    private static readonly ConcurrentQueue<RawEvent> _rawQueue = new ConcurrentQueue<RawEvent>();
    private static readonly Dictionary<string, bool> _spoolRetry = new Dictionary<string, bool>();
    private static readonly object _spoolSync = new object();
    private static readonly int[] _studyTargets = {
        0x50, 0x4C, 0x41, 0x59, 0x20, 0x4D, 0x55, 0x53, 0x49, 0x43
    };

    private static HookProc _proc;
    private static IntPtr _hook = IntPtr.Zero;
    private static uint _tid;
    private static NotifyIcon _tray;
    private static volatile bool _paused;
    private static bool _quit;
    private static bool _supervisor;
    private static volatile bool _resetStudyPending;
    private static long _captureAfterTick = long.MaxValue;
    private static StreamWriter _writer;
    private static string _dir, _path;
    private static DateTime _opened = DateTime.MinValue;
    private static Thread _flusher;
    private static bool _studyArmed;
    private static bool _feedWaiting, _feedOk;
    private static ManualResetEvent _feedDone;
    private static int _studyPos;
    private static long[] _studyHold;
    private static long[] _studyDownTimes;
    private static IntPtr _studyWindow = IntPtr.Zero;

    static KeysLog()
    {
        Special[0x08] = "<Backspace>";
        Special[0x09] = "\t";
        Special[0x1B] = "<Esc>";
        Special[0x2E] = "<Del>";
        Special[0x2D] = "<Ins>";
        Special[0x25] = "<Left>";  Special[0x26] = "<Up>";
        Special[0x27] = "<Right>"; Special[0x28] = "<Down>";
        Special[0x24] = "<Home>";  Special[0x23] = "<End>";
        Special[0x21] = "<PgUp>";  Special[0x22] = "<PgDn>";
        for (int f = 0x70; f <= 0x87; f++) Special[f] = "<F" + (f - 0x6F) + ">";
    }

    private static bool IsModifier(int vk)
    {
        return vk == 0x10 || vk == 0x11 || vk == 0x12 || vk == 0x5B || vk == 0x5C
            || (vk >= 0xA0 && vk <= 0xA5) || vk == 0x14 || vk == 0x90 || vk == 0x91
            || vk == 0xE7;
    }

    [STAThread]
    private static int Main(string[] args)
    {
        string mode = args.Length > 0 ? args[0] : "";
        bool supervisor = HasArg(args, "--supervisor");
        bool study = HasArg(args, "--study");
        bool noTray = HasArg(args, "--no-tray");
        _supervisor = supervisor;
        _dir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "KeySDetc");
        _path = Path.Combine(_dir, "keystrokes.log");

        if (mode == "--stop" || mode == "/stop")
        {
            try { EventWaitHandle.OpenExisting(@"Local\KeySDetcKeysStop").Set(); }
            catch (WaitHandleCannotBeOpenedException) { return 1; }
            DateTime deadline = DateTime.UtcNow.AddSeconds(5);
            while (DateTime.UtcNow < deadline)
            {
                Mutex m;
                if (!Mutex.TryOpenExisting(@"Local\KeySDetcKeys", out m)) return 0;
                m.Dispose();
                Thread.Sleep(100);
            }
            return 1;
        }

        if (mode == "--status" || mode == "/status")
        {
            Console.WriteLine(StatusText());
            return IsRunning() ? 0 : 1;
        }

        if (mode == "--delete-data" || mode == "/delete-data")
        {
            if (!IsRunning()) return 1;
            DeleteDone.Reset();
            DeleteRequest.Set();
            return DeleteDone.WaitOne(30000) ? 0 : 1;
        }

        if (mode == "--feed" || mode == "/feed")
        {
            if (args.Length < 2) return 2;
            string configPath = GetArg(args, "--config");
            if (string.IsNullOrEmpty(configPath))
                configPath = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "agent.yaml");
            bool waitStudy = HasStudyConfig(configPath);
            // A feed without study credentials is a synthetic compatibility test.
            // It only writes a local legacy block and must not open a consent dialog.
            if (waitStudy && !PythonRuntime.Start(AppDomain.CurrentDomain.BaseDirectory, configPath)) return 2;
            if (waitStudy)
            {
                _feedWaiting = true;
                _feedOk = false;
                _feedDone = new ManualResetEvent(false);
            }
            _studyArmed = true;
            Feed(args[1]);
            if (!waitStudy) return 0;
            if (!_feedDone.WaitOne(10000)) return 2;
            return _feedOk ? 0 : 2;
        }

        if (!supervisor)
        {
            Console.Error.WriteLine("The normal application must be started with --supervisor.");
            return 2;
        }

        if (study || mode == "/study") _studyArmed = true;

        bool fresh;
        using (Mutex only = new Mutex(true, @"Local\KeySDetcKeys", out fresh))
        {
            if (!fresh) return 0;

            _tid = GetCurrentThreadId();
            _proc = Proc;
            if (!Install()) { Console.Error.WriteLine("SetWindowsHookEx failed: " + Marshal.GetLastWin32Error()); return 2; }
            if (supervisor && !PythonRuntime.Start(AppDomain.CurrentDomain.BaseDirectory, null))
            {
                Console.Error.WriteLine("embedded Python 3.11 failed to start");
                return 2;
            }

            _paused = PythonRuntime.IsPaused();
            SetPausedState(_paused);
            _resetStudyPending = true;
            // Events seen while the consent window was open are deliberately
            // discarded. The next event is the first event of the session.
            _captureAfterTick = Stopwatch.GetTimestamp();

            _flusher = new Thread(Flusher);
            _flusher.IsBackground = true;
            _flusher.Start();

            ThreadPool.RegisterWaitForSingleObject(Stop, delegate { Quit(); }, null, Timeout.Infinite, false);
            ThreadPool.RegisterWaitForSingleObject(DeleteRequest,
                delegate { DeleteMyData(false); }, null, Timeout.Infinite, false);
            if (!noTray) MakeTray();

            SetTimer(IntPtr.Zero, UIntPtr.Zero, supervisor ? (uint)1000 : (uint)RehookMs, IntPtr.Zero);

            MSG msg;
            while (GetMessage(out msg, IntPtr.Zero, 0, 0) > 0)
            {
                if (msg.message == WM_APP_STOP) break;
                if (msg.message == WM_TIMER) {
                    Rehook();
                    continue;
                }
                TranslateMessage(ref msg);
                DispatchMessage(ref msg);
            }

            if (_hook != IntPtr.Zero) UnhookWindowsHookEx(_hook);
            lock (_sync) { _quit = true; }
            _flusher.Join(2000);
            if (_tray != null) { _tray.Visible = false; _tray.Dispose(); }
            PausedState.Reset();
            if (supervisor) PythonRuntime.Stop();
        }
        return 0;
    }

    private static bool HasArg(string[] args, string name)
    {
        foreach (string arg in args) if (arg == name || arg == "/" + name.Substring(2)) return true;
        return false;
    }

    private static string GetArg(string[] args, string name)
    {
        for (int i = 0; i + 1 < args.Length; i++)
            if (args[i] == name) return args[i + 1];
        return null;
    }

    private static bool HasStudyConfig(string configPath)
    {
        try
        {
            string text = File.ReadAllText(configPath);
            return text.Contains("study_url:") && text.Contains("study_token_file:");
        }
        catch { return false; }
    }

    // ------------------------------------------------------------- hook
    private static bool Install()
    {
        _hook = SetWindowsHookEx(WH_KEYBOARD_LL, _proc, GetModuleHandle(null), 0);
        return _hook != IntPtr.Zero;
    }

    private static void Rehook()
    {
        IntPtr old = _hook;
        if (Install()) { if (old != IntPtr.Zero) UnhookWindowsHookEx(old); }
        else _hook = old;
    }

    private static void Quit()
    {
        lock (_sync) { _quit = true; }
        PostThreadMessage(_tid, WM_APP_STOP, IntPtr.Zero, IntPtr.Zero);
    }

    // called on the hook thread: no disk I/O, no allocation beyond the char
    private static IntPtr Proc(int nCode, IntPtr wParam, IntPtr lParam)
    {
        if (nCode == 0)
        {
            int msg = wParam.ToInt32();
            if (msg == WM_KEYDOWN || msg == WM_SYSKEYDOWN || msg == WM_KEYUP || msg == WM_SYSKEYUP)
            {
                try
                {
                    long now = Stopwatch.GetTimestamp();
                    int vk = Marshal.ReadInt32(lParam);
                    int scan = Marshal.ReadInt32(lParam, 4);
                    int flags = Marshal.ReadInt32(lParam, 8);
                    _rawQueue.Enqueue(new RawEvent(now, vk, scan, flags, msg));
                }
                catch { }
            }
        }
        return CallNextHookEx(_hook, nCode, wParam, lParam);
    }

    private static void OnKey(int vk, int scan, uint flags)
    {
        if ((flags & LLKHF_INJECTED) != 0)
        {
            if (vk != VK_PACKET) return;                 // macros / remote input
            if (scan >= 0x20 && scan < 0xD800) Append(((char)scan).ToString());  // IME (Avro/Bijoy)
            return;
        }
        if (IsModifier(vk)) return;
        if (vk == VK_RETURN) { Append("\n"); return; }

        string text = Special[vk];
        if (text == null) text = Translate(vk, scan, flags);
        if (!string.IsNullOrEmpty(text)) Append(text);
    }

    private static string Translate(int vk, int scan, uint flags)
    {
        byte[] state = new byte[256];
        if ((GetAsyncKeyState(VK_SHIFT) & 0x8000) != 0 ||
            (GetAsyncKeyState(VK_LSHIFT) & 0x8000) != 0 ||
            (GetAsyncKeyState(VK_RSHIFT) & 0x8000) != 0) state[VK_SHIFT] = 0x80;
        if ((GetAsyncKeyState(VK_CAPITAL) & 0x0001) != 0) state[VK_CAPITAL] = 0x01;

        int sc = scan > 0 ? scan : (int)MapVirtualKey((uint)vk, 0);
        uint pid;
        uint tid = GetWindowThreadProcessId(GetForegroundWindow(), out pid);
        StringBuilder sb = new StringBuilder(8);
        int n = ToUnicodeEx((uint)vk, (uint)sc, state, sb, sb.Capacity,
                            (flags & LLKHF_EXTENDED), GetKeyboardLayout(tid));
        return n > 0 ? sb.ToString(0, n) : null;         // n < 0 = dead key
    }

    private static void Append(string s)
    {
        lock (_sync)
        {
            _buf.Append(s);
            if (_buf.Length >= FlushChars && !_quit) Drain(false);
        }
    }

    private static void OnStudyDown(int vk, long now, bool injected)
        {
            if (!_studyArmed || injected || _studyDown.ContainsKey(vk)) return;
            if (_studyPos == 0)
            {
                _studyWindow = GetForegroundWindow();
            }
            else if (GetForegroundWindow() != _studyWindow)
            {
                ResetStudyRepetition();
                return;
            }
            if (vk != _studyTargets[_studyPos])
            {
                ResetStudyRepetition();
                return;
    }
            _studyDown[vk] = now;
            if (_studyHold == null)
            {
                _studyHold = new long[10];
                _studyDownTimes = new long[10];
            }
            _studyDownTimes[_studyPos] = now;
            _studyPos++;
        }

        private static void OnStudyUp(int vk, long now, bool injected)
        {
            if (!_studyArmed || injected || !_studyDown.ContainsKey(vk)) return;
            if (GetForegroundWindow() != _studyWindow)
            {
                ResetStudyRepetition();
                return;
            }
            long down = _studyDown[vk];
            _studyDown.Remove(vk);
            int pos = Array.IndexOf(_studyTargets, vk);
            if (pos < 0 || pos >= _studyPos || _studyHold == null) return;
            _studyHold[pos] = now - down;
            if (_studyPos != 10 || _studyDown.Count != 0) return;
            for (int i = 0; i < 10; i++) if (_studyHold[i] == 0) return;
            long[] row = new long[19];
            for (int i = 0; i < 10; i++) row[i] = _studyHold[i];
            for (int i = 0; i < 9; i++) row[10 + i] = _studyDownTimes[i + 1] - _studyDownTimes[i];
            for (int i = 0; i < row.Length; i++)
            {
                if (row[i] < 0 || row[i] > 120 * Stopwatch.Frequency)
                {
                    ResetStudyRepetition();
                    return;
                }
            }
            _studyRows.Add(row);
            ResetStudyRepetition();
            if (_studyRows.Count == 5) WriteStudyBlock();
        }

        private static void ResetStudyRepetition()
        {
            _studyPos = 0;
            _studyDown.Clear();
            _studyHold = null;
            _studyDownTimes = null;
            _studyWindow = IntPtr.Zero;
        }

        private static void WriteStudyBlock()
        {
            string spool = Path.Combine(_dir, "study-spool");
            Directory.CreateDirectory(spool);
            string idempotencyKey = Guid.NewGuid().ToString("N");
            string block = Path.Combine(spool, "study-block-" + idempotencyKey + ".json");
            using (StreamWriter w = new StreamWriter(block, false, new UTF8Encoding(false)))
            {
                w.Write("{\"target\":\"play music\",\"idempotency_key\":\"");
                w.Write(idempotencyKey);
                w.Write("\",\"rows\":[");
                for (int r = 0; r < _studyRows.Count; r++)
                {
                    if (r > 0) w.Write(",");
                    w.Write("[");
                    for (int i = 0; i < _studyRows[r].Length; i++)
                    {
                        if (i > 0) w.Write(",");
                        w.Write(_studyRows[r][i].ToString());
                    }
                    w.Write("]");
                }
                w.Write("],\"clock_ticks_per_second\":");
                w.Write(Stopwatch.Frequency);
                w.Write("}");
            }
            _studyRows.Clear();
            _studyArmed = false;
            ThreadPool.QueueUserWorkItem(delegate(object state) {
                SubmitSpool((string)state);
            }, block);
        }

        private static void SubmitSpool(string path)
        {
            // A synthetic --feed without study credentials intentionally has no
            // embedded runtime. Leave the legacy block on disk for inspection.
            if (!PythonRuntime.Ready) return;
            lock (_spoolSync)
            {
                if (_spoolRetry.ContainsKey(path)) return;
                _spoolRetry[path] = true;
            }
            if (PythonRuntime.SubmitBlock(path))
            {
                if (_feedWaiting) { _feedOk = true; _feedDone.Set(); }
                if (DeleteSpool(path)) FinishSpool(path);
                else ThreadPool.QueueUserWorkItem(delegate(object state) {
                    RetryDelete((string)state);
                }, path);
                return;
            }
            if (_feedWaiting) { _feedOk = false; _feedDone.Set(); }
            ThreadPool.QueueUserWorkItem(delegate(object state) {
                RetrySpool((string)state);
            }, path);
        }

        private static void RetrySpool(string path)
        {
            while (true)
            {
                Thread.Sleep(30000);
                if (!File.Exists(path)) { FinishSpool(path); return; }
                if (PythonRuntime.SubmitBlock(path))
                {
                    if (DeleteSpool(path)) FinishSpool(path);
                    else ThreadPool.QueueUserWorkItem(delegate(object state) {
                        RetryDelete((string)state);
                    }, path);
                    return;
                }
            }
        }

        private static bool DeleteSpool(string path)
        {
            try { File.Delete(path); return true; }
            catch (Exception e)
            {
                Console.Error.WriteLine("spool delete failed: " + e.GetType().Name);
                return false;
            }
        }

        private static void RetryDelete(string path)
        {
            while (true)
            {
                Thread.Sleep(30000);
                if (!File.Exists(path)) { FinishSpool(path); return; }
                if (DeleteSpool(path)) { FinishSpool(path); return; }
            }
        }

        private static void FinishSpool(string path)
        {
            lock (_spoolSync) { _spoolRetry.Remove(path); }
        }

        private static void Feed(string path)
        {
            foreach (string line in File.ReadAllLines(path))
            {
                string[] p = line.Split(new char[] { ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);
                if (p.Length != 3) continue;
                int vk;
                long tick;
                if (!int.TryParse(p[1], out vk) || !long.TryParse(p[2], out tick)) continue;
                if (p[0] == "down") OnStudyDown(vk, tick, false);
                else if (p[0] == "up") OnStudyUp(vk, tick, false);
            }
        }

    // ----------------------------------------------------------- writer
    private static void Flusher()
    {
        DateTime last = DateTime.UtcNow;
        while (true)
        {
            Thread.Sleep(250);
            if (_resetStudyPending)
            {
                ResetStudyRepetition();
                _resetStudyPending = false;
            }
            RawEvent item;
            while (_rawQueue.TryDequeue(out item))
            {
                if (item.Tick <= _captureAfterTick) continue;
                long now = item.Tick;
                long timestampNs = (long)(now * 1000000000.0 / Stopwatch.Frequency);
                PythonRuntime.Push(timestampNs, item.Vk, item.Scan, item.Flags, item.Message);
                if (_paused) continue;
                if (item.Message == WM_KEYDOWN || item.Message == WM_SYSKEYDOWN)
                {
                    OnStudyDown(item.Vk, now, (item.Flags & LLKHF_INJECTED) != 0);
                    OnKey(item.Vk, item.Scan, (uint)item.Flags);
                }
                else OnStudyUp(item.Vk, now, (item.Flags & LLKHF_INJECTED) != 0);
            }
            lock (_sync)
            {
                if (_quit) { Drain(true); return; }
                bool force = (DateTime.UtcNow - last).TotalMilliseconds >= FlushMs;
                Drain(force);
                if (force) last = DateTime.UtcNow;
            }
        }
    }

    private static void Drain(bool force)
    {
        if (_buf.Length == 0) return;
        string all = _buf.ToString();
        _buf.Length = 0;
        int cut = all.LastIndexOf('\n');
        string ready, rest;
        if (cut >= 0) { ready = all.Substring(0, cut + 1); rest = all.Substring(cut + 1); }
        else { ready = ""; rest = all; }
        if (force && rest.Length > 0) { ready += rest + "\n"; rest = ""; }
        _buf.Append(rest);
        if (ready.Length > 0) WriteLines(ready);
    }

    private static void WriteLines(string block)
    {
        EnsureWriter();
        if (_writer == null) return;
        string app = ForegroundName();
        foreach (string raw in block.Split('\n'))
        {
            string line = raw.TrimEnd('\r');
            if (line.Length == 0) continue;
            _writer.Write("[");
            _writer.Write(DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));
            _writer.Write("] ");
            _writer.Write(app);
            _writer.Write(" | ");
            _writer.WriteLine(line);
        }
        _writer.Flush();
    }

    private static void EnsureWriter()
    {
        DateTime today = DateTime.Today;
        if (_writer != null && _opened == today) return;
        if (_writer != null) { _writer.Flush(); _writer.Dispose(); _writer = null; }
        try
        {
            Directory.CreateDirectory(_dir);
            FileStream fs = new FileStream(_path, FileMode.Append, FileAccess.Write, FileShare.ReadWrite);
            _writer = new StreamWriter(fs, new UTF8Encoding(false));
            _opened = today;
        }
        catch (IOException) { _writer = null; }
    }

    private static void CloseWriterLocked()
    {
        if (_writer == null) return;
        _writer.Flush();
        _writer.Dispose();
        _writer = null;
    }

    private static void CloseWriterAndClearBuffer()
    {
        lock (_sync)
        {
            _buf.Length = 0;
            CloseWriterLocked();
        }
    }

    private static string ForegroundName()
    {
        try
        {
            uint pid;
            GetWindowThreadProcessId(GetForegroundWindow(), out pid);
            return Process.GetProcessById((int)pid).ProcessName;
        }
        catch { return "?"; }
    }

    // ------------------------------------------------------------ tray
    private static void MakeTray()
    {
        ContextMenuStrip menu = new ContextMenuStrip();
        menu.Items.Add("Open log", null, delegate { OpenLog(); });
        menu.Items.Add("Status", null, delegate { ShowStatus(); });
        menu.Items.Add("Pause / resume", null, delegate { PauseToggle(); });
        menu.Items.Add("Delete my data", null, delegate { DeleteMyData(true); });
        menu.Items.Add("Stop", null, delegate { Quit(); });

        _tray = new NotifyIcon();
        _tray.Icon = SystemIcons.Application;
        _tray.Text = "keysdetc-keys";
        _tray.ContextMenuStrip = menu;
        _tray.DoubleClick += delegate { OpenLog(); };
        _tray.Visible = true;
    }

    private static void OpenLog()
    {
        try { Process.Start(_path); }
        catch { }
    }

    private static void UpdateTray()
    {
        if (_tray == null) return;
        _tray.Text = _paused ? "keysdetc-keys (paused)" : "keysdetc-keys";
        ShowStatus();
    }

    private static void PauseToggle()
    {
        _paused = !_paused;
        _resetStudyPending = true;
        if (_supervisor)
        {
            if (!PythonRuntime.SetPaused(_paused))
            {
                _paused = !_paused;
                MessageBox.Show("The embedded agent could not change its pause state.",
                    "KeySDetc", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }
        else AgentPause.Set();
        SetPausedState(_paused);
        UpdateTray();
    }

    private static void SetPausedState(bool paused)
    {
        if (paused) PausedState.Set();
        else PausedState.Reset();
    }

    private static bool DeleteMyData(bool confirm)
    {
        if (confirm && MessageBox.Show(
            "Delete all KeySDetc data on this PC and the configured server?\n\n"
            + "Recording will remain paused afterwards. This cannot be undone.",
            "KeySDetc", MessageBoxButtons.YesNo, MessageBoxIcon.Warning,
            MessageBoxDefaultButton.Button2) != DialogResult.Yes) return false;

        bool deleted = false;
        try
        {
            _paused = true;
            SetPausedState(true);
            _resetStudyPending = true;
            CloseWriterAndClearBuffer();
            deleted = PythonRuntime.SetPaused(true);
            if (_supervisor) deleted = PythonRuntime.DeleteData() && deleted;
            try { File.Delete(_path); } catch { deleted = false; }
            if (confirm)
            {
                UpdateTray();
                MessageBox.Show(deleted ? "Your KeySDetc data was deleted and recording is paused."
                                        : "Local deletion completed, but the embedded agent could not confirm every copy.",
                                "KeySDetc", MessageBoxButtons.OK,
                                deleted ? MessageBoxIcon.Information : MessageBoxIcon.Warning);
            }
            return deleted;
        }
        finally
        {
            DeleteDone.Set();
        }
    }

    private static void ShowStatus()
    {
        if (_tray == null) return;
        _tray.BalloonTipTitle = "keysdetc-keys";
        _tray.BalloonTipText = StatusText();
        _tray.ShowBalloonTip(4000);
    }

    private static bool IsRunning()
    {
        Mutex m;
        if (!Mutex.TryOpenExisting(@"Local\KeySDetcKeys", out m)) return false;
        m.Dispose();
        return true;
    }

    private static string StatusText()
    {
        StringBuilder sb = new StringBuilder();
        bool running = IsRunning();
        bool paused = _paused;
        if (running)
        {
            try { paused = PausedState.WaitOne(0); } catch { }
        }
        sb.Append(!running ? "not running" : (paused ? "paused" : "running"));
        sb.Append(", log: ");
        sb.Append(_path);
        try
        {
            FileInfo fi = new FileInfo(_path);
            if (!fi.Exists) { sb.Append(", no file yet"); return sb.ToString(); }
            sb.Append(", ");
            sb.Append(fi.Length);
            sb.Append(" bytes, last write ");
            sb.Append(fi.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss"));
            int lines = 0;
            using (FileStream fs = new FileStream(_path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            using (StreamReader sr = new StreamReader(fs))
            {
                while (sr.ReadLine() != null) lines++;
            }
            sb.Append(", ");
            sb.Append(lines);
            sb.Append(" lines");
        }
        catch (Exception e) { sb.Append(", stat failed: "); sb.Append(e.GetType().Name); }
        return sb.ToString();
    }
}
