using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("Sprivo")]
[assembly: AssemblyDescription("Sprivo 短视频 AI 视听拉片与爆款重构工作台")]
[assembly: AssemblyCompany("Sprivo Studio")]
[assembly: AssemblyProduct("Sprivo")]
[assembly: AssemblyVersion("2.0.0.0")]
[assembly: AssemblyFileVersion("2.0.0.0")]

namespace SprivoLauncher
{
    internal static class NativeMethods
    {
        public const int WS_EX_LAYERED = 0x80000;
        public const int WS_EX_TOOLWINDOW = 0x00000080;
        public const int ULW_ALPHA = 0x02;
        public const byte AC_SRC_OVER = 0x00;
        public const byte AC_SRC_ALPHA = 0x01;

        [StructLayout(LayoutKind.Sequential)]
        public struct POINT
        {
            public int x;
            public int y;
            public POINT(int x, int y) { this.x = x; this.y = y; }
        }

        [StructLayout(LayoutKind.Sequential)]
        public struct SIZE
        {
            public int cx;
            public int cy;
            public SIZE(int cx, int cy) { this.cx = cx; this.cy = cy; }
        }

        [StructLayout(LayoutKind.Sequential, Pack = 1)]
        public struct BLENDFUNCTION
        {
            public byte BlendOp;
            public byte BlendFlags;
            public byte SourceConstantAlpha;
            public byte AlphaFormat;
        }

        [DllImport("user32.dll", SetLastError = true)]
        public static extern bool SetProcessDPIAware();

        [DllImport("user32.dll", ExactSpelling = true, SetLastError = true)]
        public static extern bool UpdateLayeredWindow(
            IntPtr hwnd,
            IntPtr hdcDst,
            ref POINT pptDst,
            ref SIZE psize,
            IntPtr hdcSrc,
            ref POINT pptSrc,
            int crKey,
            ref BLENDFUNCTION pblend,
            int dwFlags);

        [DllImport("user32.dll", ExactSpelling = true, SetLastError = true)]
        public static extern IntPtr GetDC(IntPtr hWnd);

        [DllImport("user32.dll", ExactSpelling = true)]
        public static extern int ReleaseDC(IntPtr hWnd, IntPtr hDC);

        [DllImport("gdi32.dll", ExactSpelling = true, SetLastError = true)]
        public static extern IntPtr CreateCompatibleDC(IntPtr hDC);

        [DllImport("gdi32.dll", ExactSpelling = true, SetLastError = true)]
        public static extern bool DeleteDC(IntPtr hdc);

        [DllImport("gdi32.dll", ExactSpelling = true)]
        public static extern IntPtr SelectObject(IntPtr hDC, IntPtr hObject);

        [DllImport("gdi32.dll", ExactSpelling = true, SetLastError = true)]
        public static extern bool DeleteObject(IntPtr hObject);
    }

    internal static class Program
    {
        private const string BaseUrl = "http://127.0.0.1:8000";
        private const string MutexName = "Local\\SprivoWorkbenchV2SingleInstance";

        [STAThread]
        private static void Main(string[] args)
        {
            try { NativeMethods.SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            // 支持 --preview-splash <pngPath> 用于离线验证渲染帧画质
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (string.Equals(args[i], "--preview-splash", StringComparison.OrdinalIgnoreCase))
                {
                    using (Bitmap bmp = SplashRenderer.RenderFrame(540, 320, 1.35f, 1.0f, "正在启动 AI 视听核心与 MCP 服务..."))
                    {
                        bmp.Save(args[i + 1], ImageFormat.Png);
                    }
                    return;
                }
            }

            bool createdNew;
            using (Mutex mutex = new Mutex(true, MutexName, out createdNew))
            {
                if (!createdNew)
                {
                    string rootDir = Path.GetDirectoryName(Application.ExecutablePath) ?? Environment.CurrentDirectory;
                    LauncherHelper.OpenAppWindow(rootDir, BaseUrl, false);
                    return;
                }

                bool browserOnly = false;
                for (int i = 0; i < args.Length; i++)
                {
                    if (string.Equals(args[i], "--browser", StringComparison.OrdinalIgnoreCase))
                    {
                        browserOnly = true;
                    }
                }

                Application.Run(new SprivoTrayContext(browserOnly));
            }
        }
    }

    internal static class SplashRenderer
    {
        private static GraphicsPath CreateRoundedRect(RectangleF bounds, float radius)
        {
            GraphicsPath path = new GraphicsPath();
            float d = radius * 2f;
            path.AddArc(bounds.X, bounds.Y, d, d, 180, 90);
            path.AddArc(bounds.Right - d, bounds.Y, d, d, 270, 90);
            path.AddArc(bounds.Right - d, bounds.Bottom - d, d, d, 0, 90);
            path.AddArc(bounds.X, bounds.Bottom - d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }

        public static Bitmap RenderFrame(int canvasW, int canvasH, float timeSec, float fadeAlpha, string statusText)
        {
            Bitmap bmp = new Bitmap(canvasW, canvasH, PixelFormat.Format32bppPArgb);
            using (Graphics g = Graphics.FromImage(bmp))
            {
                g.SmoothingMode = SmoothingMode.HighQuality;
                g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                g.PixelOffsetMode = PixelOffsetMode.HighQuality;
                g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
                g.Clear(Color.Transparent);

                int padX = 42;
                int padY = 36;
                RectangleF card = new RectangleF(padX, padY, canvasW - padX * 2, canvasH - padY * 2);
                float radius = 28f;

                // 1. 多层柔和弥散外投影（Apple 悬浮卡片立体感）
                for (int layer = 7; layer >= 1; layer--)
                {
                    float spread = layer * 3.6f;
                    float offsetY = layer * 1.9f;
                    int alpha = (int)((16 - layer * 1.8f) * fadeAlpha);
                    if (alpha <= 0) continue;
                    RectangleF shadowRect = new RectangleF(
                        card.X - spread * 0.55f,
                        card.Y + offsetY - spread * 0.25f,
                        card.Width + spread * 1.1f,
                        card.Height + spread * 0.9f
                    );
                    using (GraphicsPath sp = CreateRoundedRect(shadowRect, radius + spread * 0.35f))
                    using (SolidBrush sb = new SolidBrush(Color.FromArgb(alpha, 0, 0, 0)))
                    {
                        g.FillPath(sb, sp);
                    }
                }

                // 2. 液态玻璃深空黑主体底面
                using (GraphicsPath cardPath = CreateRoundedRect(card, radius))
                {
                    Region prevClip = g.Clip;
                    g.SetClip(cardPath);

                    using (LinearGradientBrush bgBrush = new LinearGradientBrush(
                        card,
                        Color.FromArgb(242, 22, 24, 30),
                        Color.FromArgb(246, 11, 12, 16),
                        115f))
                    {
                        g.FillPath(bgBrush, cardPath);
                    }

                    // 3. 动态柔和极光呼吸光斑（随 timeSec 优雅漂移）
                    float driftX = (float)Math.Sin(timeSec * 1.25f) * 34f;
                    float driftY = (float)Math.Cos(timeSec * 0.9f) * 14f;
                    DrawSoftGlow(g, card.X + card.Width * 0.30f + driftX, card.Y + 18f + driftY, 175f, Color.FromArgb(52, 39, 137, 238));
                    DrawSoftGlow(g, card.X + card.Width * 0.72f - driftX * 0.8f, card.Bottom - 20f - driftY, 155f, Color.FromArgb(44, 32, 184, 201));

                    // 4. 顶部柔滑光学玻璃反光（三段指数衰减，零硬截断线）
                    RectangleF glossRect = new RectangleF(card.X, card.Y, card.Width, card.Height * 0.62f);
                    using (LinearGradientBrush glossBrush = new LinearGradientBrush(
                        glossRect,
                        Color.FromArgb(20, 255, 255, 255),
                        Color.FromArgb(0, 255, 255, 255),
                        90f))
                    {
                        ColorBlend gcb = new ColorBlend();
                        gcb.Positions = new float[] { 0.0f, 0.45f, 1.0f };
                        gcb.Colors = new Color[]
                        {
                            Color.FromArgb(20, 255, 255, 255),
                            Color.FromArgb(5, 255, 255, 255),
                            Color.FromArgb(0, 255, 255, 255)
                        };
                        glossBrush.InterpolationColors = gcb;
                        g.FillRectangle(glossBrush, glossRect);
                    }

                    // 5. 高清矢量 Sprivo 三柱律动 Logo（居中徽标底座 + 60fps 音浪起伏）
                    float badgeSize = 66f;
                    float badgeX = card.X + (card.Width - badgeSize) / 2f;
                    float badgeY = card.Y + 30f;
                    RectangleF badgeRect = new RectangleF(badgeX, badgeY, badgeSize, badgeSize);

                    // 徽标后方微光
                    DrawSoftGlow(g, badgeX + badgeSize / 2f, badgeY + badgeSize / 2f, 56f, Color.FromArgb(46, 32, 184, 201));

                    using (GraphicsPath bp = CreateRoundedRect(badgeRect, 18f))
                    {
                        using (LinearGradientBrush bbg = new LinearGradientBrush(
                            badgeRect,
                            Color.FromArgb(255, 32, 36, 46),
                            Color.FromArgb(255, 19, 21, 28),
                            90f))
                        {
                            g.FillPath(bbg, bp);
                        }
                        using (Pen bpen = new Pen(Color.FromArgb(45, 255, 255, 255), 1.1f))
                        {
                            g.DrawPath(bpen, bp);
                        }
                    }

                    // 绘制 3 根矢量律动柱（精确还原 Sprivo 蓝青三柱并赋予正弦相位呼吸动效）
                    DrawAnimatedSprivoBars(g, badgeRect, timeSec);

                    // 6. Apple 居中排印：Sprivo + 2.0 玻璃胶囊
                    using (Font titleFont = new Font("Segoe UI Semibold", 19f, FontStyle.Bold, GraphicsUnit.Pixel))
                    using (Font verFont = new Font("Segoe UI Semibold", 10.5f, FontStyle.Bold, GraphicsUnit.Pixel))
                    using (Font subFont = new Font("Microsoft YaHei UI", 12.2f, FontStyle.Regular, GraphicsUnit.Pixel))
                    using (Font statusFont = new Font("Microsoft YaHei UI", 11.2f, FontStyle.Regular, GraphicsUnit.Pixel))
                    {
                        string title = "Sprivo";
                        string ver = "2.0";
                        StringFormat typoFmt = StringFormat.GenericTypographic;
                        SizeF titleSz = g.MeasureString(title, titleFont, PointF.Empty, typoFmt);
                        SizeF verSz = g.MeasureString(ver, verFont, PointF.Empty, typoFmt);
                        float pillW = verSz.Width + 12f;
                        float pillH = 18f;
                        float gap = 8f;
                        float totalW = titleSz.Width + gap + pillW;
                        float startX = card.X + (card.Width - totalW) / 2f;
                        float titleY = badgeRect.Bottom + 16f;

                        using (SolidBrush tb = new SolidBrush(Color.FromArgb(248, 245, 245, 247)))
                        {
                            g.DrawString(title, titleFont, tb, startX, titleY, typoFmt);
                        }

                        RectangleF pillRect = new RectangleF(startX + titleSz.Width + gap, titleY + (titleSz.Height - pillH) / 2f + 1f, pillW, pillH);
                        using (GraphicsPath pp = CreateRoundedRect(pillRect, 6f))
                        using (SolidBrush pbg = new SolidBrush(Color.FromArgb(45, 10, 132, 255)))
                        using (Pen ppen = new Pen(Color.FromArgb(90, 90, 200, 250), 1f))
                        {
                            g.FillPath(pbg, pp);
                            g.DrawPath(ppen, pp);
                        }
                        using (SolidBrush vb = new SolidBrush(Color.FromArgb(245, 118, 214, 255)))
                        {
                            float vx = pillRect.X + (pillRect.Width - verSz.Width) / 2f;
                            float vy = pillRect.Y + (pillRect.Height - verSz.Height) / 2f;
                            g.DrawString(ver, verFont, vb, vx, vy, typoFmt);
                        }

                        // 副标题
                        string sub = "短视频 AI 视听拉片与爆款重构工作台";
                        SizeF subSz = g.MeasureString(sub, subFont);
                        using (SolidBrush subBrush = new SolidBrush(Color.FromArgb(175, 161, 161, 166)))
                        {
                            g.DrawString(sub, subFont, subBrush, card.X + (card.Width - subSz.Width) / 2f, titleY + 30f);
                        }

                        // 7. 底部 Apple 流光进度条（3.5px 细槽 + 蓝青流光扫过）
                        float barW = 240f;
                        float barH = 3.5f;
                        float barX = card.X + (card.Width - barW) / 2f;
                        float barY = card.Bottom - 44f;
                        RectangleF trackRect = new RectangleF(barX, barY, barW, barH);
                        using (GraphicsPath tp = CreateRoundedRect(trackRect, barH / 2f))
                        using (SolidBrush tbg = new SolidBrush(Color.FromArgb(30, 255, 255, 255)))
                        {
                            g.FillPath(tbg, tp);
                        }

                        // 往返流光光段（Ease-In-Out 正弦往返）
                        float cycle = (float)(0.5 - 0.5 * Math.Cos(timeSec * 2.4f));
                        float segW = 86f;
                        float segX = barX + (barW - segW) * cycle;
                        RectangleF segRect = new RectangleF(segX, barY, segW, barH);
                        using (GraphicsPath sp = CreateRoundedRect(segRect, barH / 2f))
                        using (LinearGradientBrush sbg = new LinearGradientBrush(
                            segRect,
                            Color.FromArgb(255, 39, 137, 238),
                            Color.FromArgb(255, 32, 184, 201),
                            0f))
                        {
                            g.FillPath(sbg, sp);
                        }

                        // 底部克制状态文案
                        SizeF stSz = g.MeasureString(statusText, statusFont);
                        using (SolidBrush stBrush = new SolidBrush(Color.FromArgb(140, 148, 163, 184)))
                        {
                            g.DrawString(statusText, statusFont, stBrush, card.X + (card.Width - stSz.Width) / 2f, barY + 12f);
                        }
                    }

                    g.Clip = prevClip;

                    // 8. 液态玻璃 1px 细描边 + 顶部光学高光棱线
                    using (Pen outerBorder = new Pen(Color.FromArgb(38, 255, 255, 255), 1f))
                    {
                        g.DrawPath(outerBorder, cardPath);
                    }
                    using (LinearGradientBrush topEdgeBrush = new LinearGradientBrush(
                        new PointF(card.X + 24f, card.Y),
                        new PointF(card.Right - 24f, card.Y),
                        Color.FromArgb(0, 255, 255, 255),
                        Color.FromArgb(0, 255, 255, 255)))
                    {
                        ColorBlend cb = new ColorBlend();
                        cb.Positions = new float[] { 0.0f, 0.28f, 0.5f, 0.72f, 1.0f };
                        cb.Colors = new Color[]
                        {
                            Color.FromArgb(0, 255, 255, 255),
                            Color.FromArgb(95, 255, 255, 255),
                            Color.FromArgb(150, 255, 255, 255),
                            Color.FromArgb(95, 255, 255, 255),
                            Color.FromArgb(0, 255, 255, 255)
                        };
                        topEdgeBrush.InterpolationColors = cb;
                        using (Pen topPen = new Pen(topEdgeBrush, 1.2f))
                        {
                            g.DrawLine(topPen, card.X + radius, card.Y + 0.8f, card.Right - radius, card.Y + 0.8f);
                        }
                    }
                }
            }
            return bmp;
        }

        private static void DrawSoftGlow(Graphics g, float cx, float cy, float radius, Color centerColor)
        {
            RectangleF rect = new RectangleF(cx - radius, cy - radius, radius * 2f, radius * 2f);
            using (GraphicsPath gp = new GraphicsPath())
            {
                gp.AddEllipse(rect);
                using (PathGradientBrush pgb = new PathGradientBrush(gp))
                {
                    pgb.CenterColor = centerColor;
                    pgb.SurroundColors = new Color[] { Color.FromArgb(0, centerColor.R, centerColor.G, centerColor.B) };
                    g.FillPath(pgb, gp);
                }
            }
        }

        private static void DrawAnimatedSprivoBars(Graphics g, RectangleF box, float t)
        {
            // 三根律动柱，基于原始 SVG (x=10,27,44; w=8) 比例并叠加流畅波浪呼吸动画
            float scale = box.Width / 64f;
            float wave1 = (float)Math.Sin(t * 4.2f) * 3.8f;
            float wave2 = (float)Math.Sin(t * 4.2f - 1.15f) * 4.8f;
            float wave3 = (float)Math.Sin(t * 4.2f - 2.30f) * 3.8f;

            float barW = 8.2f * scale;
            float barRadius = 3.2f * scale;

            // 左柱 (#2789EE)
            float h1 = (31f + wave1) * scale;
            RectangleF r1 = new RectangleF(box.X + 11f * scale, box.Y + 49f * scale - h1, barW, h1);
            using (GraphicsPath p1 = CreateRoundedRect(r1, barRadius))
            using (SolidBrush b1 = new SolidBrush(Color.FromArgb(255, 39, 137, 238)))
            {
                g.FillPath(b1, p1);
            }

            // 中柱 (蓝青渐变)
            float h2 = (22f + wave2) * scale;
            RectangleF r2 = new RectangleF(box.X + 27.9f * scale, box.Y + 52f * scale - h2, barW, h2);
            using (GraphicsPath p2 = CreateRoundedRect(r2, barRadius))
            using (LinearGradientBrush b2 = new LinearGradientBrush(
                r2,
                Color.FromArgb(255, 39, 137, 238),
                Color.FromArgb(255, 32, 184, 201),
                90f))
            {
                g.FillPath(b2, p2);
            }

            // 右柱 (#20B8C9)
            float h3 = (34f + wave3) * scale;
            RectangleF r3 = new RectangleF(box.X + 44.8f * scale, box.Y + 47f * scale - h3, barW, h3);
            using (GraphicsPath p3 = CreateRoundedRect(r3, barRadius))
            using (SolidBrush b3 = new SolidBrush(Color.FromArgb(255, 32, 184, 201)))
            {
                g.FillPath(b3, p3);
            }
        }
    }

    internal sealed class LiquidSplashForm : Form
    {
        private const int CanvasW = 540;
        private const int CanvasH = 320;

        private readonly System.Windows.Forms.Timer _animTimer;
        private readonly Stopwatch _clock = new Stopwatch();
        private string _statusText = "正在唤醒 AI 视听核心...";
        private bool _fadingOut;
        private float _fadeOutStartSec;
        private Action _onFadeOutComplete;

        public LiquidSplashForm()
        {
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.Manual;
            Size = new Size(CanvasW, CanvasH);
            TopMost = true;
            ShowInTaskbar = false;

            Rectangle workArea = Screen.PrimaryScreen.WorkingArea;
            Location = new Point(
                workArea.Left + (workArea.Width - CanvasW) / 2,
                workArea.Top + (workArea.Height - CanvasH) / 2
            );

            _animTimer = new System.Windows.Forms.Timer();
            _animTimer.Interval = 16; // ~60fps 丝滑动画
            _animTimer.Tick += OnAnimationTick;
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.ExStyle |= NativeMethods.WS_EX_LAYERED | NativeMethods.WS_EX_TOOLWINDOW;
                return cp;
            }
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            _clock.Start();
            RenderToLayeredWindow(0.01f, 0.08f);
            _animTimer.Start();
        }

        public void SetStatus(string text)
        {
            if (IsDisposed) return;
            if (InvokeRequired)
            {
                BeginInvoke(new Action<string>(SetStatus), text);
                return;
            }
            _statusText = text;
        }

        public void FadeOutAndClose(Action onCompleted)
        {
            if (IsDisposed)
            {
                if (onCompleted != null) onCompleted();
                return;
            }
            if (InvokeRequired)
            {
                BeginInvoke(new Action<Action>(FadeOutAndClose), onCompleted);
                return;
            }
            if (_fadingOut) return;
            _fadingOut = true;
            _fadeOutStartSec = (float)_clock.Elapsed.TotalSeconds;
            _onFadeOutComplete = onCompleted;
        }

        private void OnAnimationTick(object sender, EventArgs e)
        {
            float t = (float)_clock.Elapsed.TotalSeconds;
            float alpha;

            if (_fadingOut)
            {
                float p = (t - _fadeOutStartSec) / 0.24f;
                if (p >= 1.0f)
                {
                    _animTimer.Stop();
                    Action cb = _onFadeOutComplete;
                    _onFadeOutComplete = null;
                    Close();
                    Dispose();
                    if (cb != null) cb();
                    return;
                }
                // Ease-Out 优雅淡出
                alpha = (1.0f - p) * (1.0f - p);
            }
            else
            {
                // 260ms Ease-Out Cubic 淡入
                float p = Math.Min(1.0f, t / 0.26f);
                alpha = 1.0f - (1.0f - p) * (1.0f - p) * (1.0f - p);
            }

            RenderToLayeredWindow(t, alpha);
        }

        private void RenderToLayeredWindow(float timeSec, float alpha)
        {
            if (!IsHandleCreated || IsDisposed) return;
            using (Bitmap bmp = SplashRenderer.RenderFrame(CanvasW, CanvasH, timeSec, alpha, _statusText))
            {
                IntPtr screenDc = NativeMethods.GetDC(IntPtr.Zero);
                IntPtr memDc = NativeMethods.CreateCompatibleDC(screenDc);
                IntPtr hBitmap = IntPtr.Zero;
                IntPtr oldBitmap = IntPtr.Zero;
                try
                {
                    hBitmap = bmp.GetHbitmap(Color.FromArgb(0));
                    oldBitmap = NativeMethods.SelectObject(memDc, hBitmap);

                    NativeMethods.SIZE size = new NativeMethods.SIZE(CanvasW, CanvasH);
                    NativeMethods.POINT pointSource = new NativeMethods.POINT(0, 0);
                    NativeMethods.POINT topPos = new NativeMethods.POINT(Left, Top);
                    NativeMethods.BLENDFUNCTION blend = new NativeMethods.BLENDFUNCTION();
                    blend.BlendOp = NativeMethods.AC_SRC_OVER;
                    blend.BlendFlags = 0;
                    blend.SourceConstantAlpha = (byte)Math.Max(0, Math.Min(255, (int)(alpha * 255f)));
                    blend.AlphaFormat = NativeMethods.AC_SRC_ALPHA;

                    NativeMethods.UpdateLayeredWindow(
                        Handle,
                        screenDc,
                        ref topPos,
                        ref size,
                        memDc,
                        ref pointSource,
                        0,
                        ref blend,
                        NativeMethods.ULW_ALPHA
                    );
                }
                finally
                {
                    NativeMethods.ReleaseDC(IntPtr.Zero, screenDc);
                    if (hBitmap != IntPtr.Zero)
                    {
                        NativeMethods.SelectObject(memDc, oldBitmap);
                        NativeMethods.DeleteObject(hBitmap);
                    }
                    NativeMethods.DeleteDC(memDc);
                }
            }
        }
    }

    internal sealed class SprivoTrayContext : ApplicationContext
    {
        private const string BaseUrl = "http://127.0.0.1:8000";
        private readonly bool _browserOnly;
        private readonly string _rootDir;
        private readonly string _backendDir;
        private readonly string _logsDir;
        private readonly Icon _appIcon;
        private readonly NotifyIcon _trayIcon;
        private Process _backendProc;
        private bool _ownedBackend;
        private bool _exiting;

        public SprivoTrayContext(bool browserOnly)
        {
            _browserOnly = browserOnly;
            _rootDir = Path.GetDirectoryName(Application.ExecutablePath) ?? Environment.CurrentDirectory;
            _backendDir = Path.Combine(_rootDir, "workbench-source", "backend");
            _logsDir = Path.Combine(_rootDir, "workbench-data", "logs");
            Directory.CreateDirectory(_logsDir);

            _appIcon = Icon.ExtractAssociatedIcon(Application.ExecutablePath) ?? SystemIcons.Application;

            ContextMenuStrip menu = new ContextMenuStrip();
            menu.Items.Add("打开 Sprivo 工作台", null, delegate { LauncherHelper.OpenAppWindow(_rootDir, BaseUrl, false); });
            menu.Items.Add("在默认浏览器中打开", null, delegate { LauncherHelper.OpenAppWindow(_rootDir, BaseUrl, true); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("复制 MCP 接入地址 (/mcp)", null, delegate
            {
                Clipboard.SetText(BaseUrl + "/mcp");
                ShowBalloon("已复制 MCP 地址", BaseUrl + "/mcp 可直接配置到 Antigravity / Codex");
            });
            menu.Items.Add("复制外部 Agent 接入说明 (/skill.md)", null, delegate
            {
                Clipboard.SetText(BaseUrl + "/skill.md");
                ShowBalloon("已复制 Skill 地址", BaseUrl + "/skill.md");
            });
            menu.Items.Add("打开运行日志目录", null, delegate
            {
                Process.Start("explorer.exe", _logsDir);
            });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("退出 Sprivo", null, delegate { ExitApplication(); });

            _trayIcon = new NotifyIcon();
            _trayIcon.Icon = _appIcon;
            _trayIcon.Text = "Sprivo v2.0 · 运行中 (127.0.0.1:8000)";
            _trayIcon.ContextMenuStrip = menu;
            _trayIcon.Visible = true;
            _trayIcon.DoubleClick += delegate { LauncherHelper.OpenAppWindow(_rootDir, BaseUrl, false); };

            StartWorkbenchAsync();
        }

        private void StartWorkbenchAsync()
        {
            LiquidSplashForm splash = new LiquidSplashForm();
            splash.Show();

            ThreadPool.QueueUserWorkItem(delegate
            {
                Stopwatch sw = Stopwatch.StartNew();
                try
                {
                    bool alreadyRunning = LauncherHelper.IsHealthOk(BaseUrl);
                    bool ok = alreadyRunning;

                    if (!alreadyRunning)
                    {
                        splash.SetStatus("正在唤醒 AI 视听核心引擎...");
                        StartBackendProcess();

                        for (int i = 0; i < 45; i++)
                        {
                            if (_exiting) return;
                            if (i == 4) splash.SetStatus("正在挂载 LangGraph 编排与 FastMCP 端点...");
                            if (i == 10) splash.SetStatus("正在准备本地工作区...");
                            if (LauncherHelper.IsHealthOk(BaseUrl))
                            {
                                ok = true;
                                break;
                            }
                            if (_backendProc != null && _backendProc.HasExited)
                            {
                                break;
                            }
                            Thread.Sleep(320);
                        }
                    }
                    else
                    {
                        _ownedBackend = false;
                        splash.SetStatus("核心服务已就绪，正在打开工作台...");
                    }

                    // 保证至少展示 1.15s 完整流畅的开屏律动，避免一闪而过显得生硬
                    int minShowMs = alreadyRunning ? 650 : 1150;
                    int remain = minShowMs - (int)sw.ElapsedMilliseconds;
                    if (ok && remain > 0)
                    {
                        splash.SetStatus("已就绪，欢迎使用 Sprivo");
                        Thread.Sleep(remain);
                    }

                    if (ok)
                    {
                        splash.FadeOutAndClose(delegate
                        {
                            LauncherHelper.OpenAppWindow(_rootDir, BaseUrl, _browserOnly);
                        });
                    }
                    else
                    {
                        splash.FadeOutAndClose(delegate
                        {
                            MessageBox.Show(
                                "Sprivo 后端核心启动失败或端口 8000 被占用。\n请查看日志：" + Path.Combine(_logsDir, "backend.log"),
                                "Sprivo 启动提示",
                                MessageBoxButtons.OK,
                                MessageBoxIcon.Error
                            );
                            ExitApplication();
                        });
                    }
                }
                catch (Exception ex)
                {
                    splash.FadeOutAndClose(delegate
                    {
                        MessageBox.Show("启动 Sprivo 时发生错误：\n" + ex.Message, "Sprivo", MessageBoxButtons.OK, MessageBoxIcon.Error);
                        ExitApplication();
                    });
                }
            });
        }

        private void StartBackendProcess()
        {
            string venvPython = Path.Combine(_backendDir, ".venv", "Scripts", "python.exe");
            if (!File.Exists(venvPython))
            {
                throw new FileNotFoundException("未找到后端独立虚拟环境：" + venvPython);
            }

            string logFile = Path.Combine(_logsDir, "backend.log");
            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = venvPython;
            psi.Arguments = "-m uvicorn app.main:app --host 127.0.0.1 --port 8000";
            psi.WorkingDirectory = _backendDir;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.EnvironmentVariables["SPRIVO_FRONTEND_URL"] = BaseUrl;
            psi.EnvironmentVariables["PYTHONUTF8"] = "1";

            _backendProc = new Process();
            _backendProc.StartInfo = psi;
            _backendProc.OutputDataReceived += delegate(object s, DataReceivedEventArgs e)
            {
                if (!string.IsNullOrEmpty(e.Data)) AppendLog(logFile, e.Data);
            };
            _backendProc.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e)
            {
                if (!string.IsNullOrEmpty(e.Data)) AppendLog(logFile, e.Data);
            };

            _backendProc.Start();
            _backendProc.BeginOutputReadLine();
            _backendProc.BeginErrorReadLine();
            _ownedBackend = true;
        }

        private static readonly object LogLock = new object();

        private static void AppendLog(string logPath, string line)
        {
            try
            {
                lock (LogLock)
                {
                    File.AppendAllText(logPath, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss ") + line + Environment.NewLine, Encoding.UTF8);
                }
            }
            catch
            {
            }
        }

        private void ShowBalloon(string title, string text)
        {
            try
            {
                _trayIcon.BalloonTipTitle = title;
                _trayIcon.BalloonTipText = text;
                _trayIcon.BalloonTipIcon = ToolTipIcon.Info;
                _trayIcon.ShowBalloonTip(2500);
            }
            catch
            {
            }
        }

        private void ExitApplication()
        {
            if (_exiting) return;
            _exiting = true;

            try
            {
                _trayIcon.Visible = false;
                _trayIcon.Dispose();
            }
            catch
            {
            }

            if (_ownedBackend && _backendProc != null)
            {
                try
                {
                    if (!_backendProc.HasExited)
                    {
                        ProcessStartInfo killer = new ProcessStartInfo("taskkill", string.Format("/PID {0} /T /F", _backendProc.Id));
                        killer.CreateNoWindow = true;
                        killer.UseShellExecute = false;
                        Process p = Process.Start(killer);
                        if (p != null) p.WaitForExit(3000);
                    }
                }
                catch
                {
                    try { _backendProc.Kill(); } catch { }
                }
                finally
                {
                    _backendProc.Dispose();
                    _backendProc = null;
                }
            }

            ExitThread();
        }
    }

    internal static class LauncherHelper
    {
        public static bool IsHealthOk(string baseUrl)
        {
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create(baseUrl + "/api/health");
                req.Timeout = 1500;
                req.Method = "GET";
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                {
                    return resp.StatusCode == HttpStatusCode.OK;
                }
            }
            catch
            {
                return false;
            }
        }

        public static void OpenAppWindow(string rootDir, string url, bool browserOnly)
        {
            if (!browserOnly)
            {
                string backendDir = Path.Combine(rootDir, "workbench-source", "backend");
                string venvPython = Path.Combine(backendDir, ".venv", "Scripts", "python.exe");
                if (File.Exists(venvPython))
                {
                    // 优先以无边框 Win11 原生圆角 WebView2 一体化窗口打开，彻底无系统黑标题栏
                    ProcessStartInfo shellPsi = new ProcessStartInfo();
                    shellPsi.FileName = venvPython;
                    shellPsi.Arguments = string.Format("-m app.desktop_shell --url \"{0}\"", url);
                    shellPsi.WorkingDirectory = backendDir;
                    shellPsi.UseShellExecute = false;
                    shellPsi.CreateNoWindow = true;
                    Process.Start(shellPsi);
                    return;
                }
            }

            ProcessStartInfo psi = new ProcessStartInfo(url);
            psi.UseShellExecute = true;
            Process.Start(psi);
        }
    }
}
