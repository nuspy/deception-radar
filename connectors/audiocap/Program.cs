// audiocap: l'audio di una sola applicazione (e dei suoi processi figli), per Deception Radar.
//
//   audiocap --pid 1234 [--exclude]      audio del processo 1234 e del suo albero
//   audiocap --system                    tutto ciò che esce dagli altoparlanti
//
// Scrive su stdout campioni float32 mono little-endian; su stderr la prima riga è "RATE <hz>".
// Cattura per processo di Windows 10 2004+: ActivateAudioInterfaceAsync sul dispositivo virtuale
// VAD\Process_Loopback con AUDIOCLIENT_ACTIVATION_PARAMS. Si ferma quando si chiude stdin.
using System.Runtime.InteropServices;
using NAudio.CoreAudioApi;
using NAudio.CoreAudioApi.Interfaces;
using NAudio.Wave;

int pid = 0;
bool include = true;
bool system = false;
int rate = 48000;
for (int i = 0; i < args.Length; i++)
{
    if (args[i] == "--pid" && i + 1 < args.Length) pid = int.Parse(args[++i]);
    else if (args[i] == "--exclude") include = false;
    else if (args[i] == "--system") system = true;
    else if (args[i] == "--rate" && i + 1 < args.Length) rate = int.Parse(args[++i]);
}
if (pid == 0 && !system)
{
    Console.Error.WriteLine("usage: audiocap --pid <id> [--exclude] [--rate 48000] | --system");
    return 2;
}

var stdout = Console.OpenStandardOutput();
var stop = new ManualResetEventSlim(false);
_ = Task.Run(() =>
{
    try { Console.OpenStandardInput().ReadByte(); } catch { }
    stop.Set();
});

try
{
    if (system) return LoopbackSystem(stdout, stop);
    return ProcessLoopback.Run(pid, include, rate, stdout, stop);
}
catch (Exception e)
{
    Console.Error.WriteLine("ERROR " + e.Message);
    return 1;
}

static int LoopbackSystem(Stream stdout, ManualResetEventSlim stop)
{
    using var cap = new WasapiLoopbackCapture();
    var fmt = cap.WaveFormat;
    Console.Error.WriteLine($"RATE {fmt.SampleRate}");
    Console.Error.Flush();
    cap.DataAvailable += (_, e) => Convert.Write(stdout, e.Buffer, e.BytesRecorded, fmt);
    cap.StartRecording();
    stop.Wait();
    cap.StopRecording();
    return 0;
}

static class Convert
{
    public static void Write(Stream stdout, byte[] buf, int bytes, WaveFormat fmt)
    {
        int ch = Math.Max(1, fmt.Channels);
        int bps = fmt.BitsPerSample / 8;
        int frames = bytes / (bps * ch);
        var outBuf = new byte[frames * 4];
        bool isFloat = fmt.Encoding == WaveFormatEncoding.IeeeFloat ||
                       (fmt.Encoding == WaveFormatEncoding.Extensible && fmt.BitsPerSample == 32);
        for (int f = 0; f < frames; f++)
        {
            float sum = 0;
            for (int c = 0; c < ch; c++)
            {
                int o = (f * ch + c) * bps;
                sum += bps switch
                {
                    4 when isFloat => BitConverter.ToSingle(buf, o),
                    4 => BitConverter.ToInt32(buf, o) / 2147483648f,
                    2 => BitConverter.ToInt16(buf, o) / 32768f,
                    _ => 0f,
                };
            }
            BitConverter.TryWriteBytes(new Span<byte>(outBuf, f * 4, 4), sum / ch);
        }
        stdout.Write(outBuf, 0, outBuf.Length);
        stdout.Flush();
    }
}

static class ProcessLoopback
{
    const string VirtualDevice = "VAD\\Process_Loopback";

    [StructLayout(LayoutKind.Sequential)]
    struct ActivationParams
    {
        public int ActivationType;      // 1 = AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK
        public int TargetProcessId;
        public int ProcessLoopbackMode; // 0 = includi l'albero, 1 = escludi
    }

    [StructLayout(LayoutKind.Sequential)]
    struct PropVariantBlob
    {
        public ushort vt;               // VT_BLOB = 65
        public ushort r1, r2, r3;
        public uint cbSize;
        public IntPtr pBlobData;
    }

    [ComImport, Guid("72A22D78-CDE4-431D-B8CC-843A71199B6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IActivateAudioInterfaceAsyncOperation
    {
        void GetActivateResult(out int activateResult, [MarshalAs(UnmanagedType.IUnknown)] out object activatedInterface);
    }

    [ComImport, Guid("41D949AB-9862-444A-80F6-C261334DA5EB"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IActivateAudioInterfaceCompletionHandler
    {
        void ActivateCompleted(IActivateAudioInterfaceAsyncOperation activateOperation);
    }

    [ComImport, Guid("94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAgileObject { }

    [DllImport("Mmdevapi.dll", ExactSpelling = true, PreserveSig = false)]
    static extern void ActivateAudioInterfaceAsync([MarshalAs(UnmanagedType.LPWStr)] string deviceInterfacePath,
        [MarshalAs(UnmanagedType.LPStruct)] Guid riid, IntPtr activationParams,
        IActivateAudioInterfaceCompletionHandler completionHandler, out IActivateAudioInterfaceAsyncOperation op);

    sealed class Handler : IActivateAudioInterfaceCompletionHandler, IAgileObject
    {
        public readonly TaskCompletionSource<IAudioClient> Done = new();
        public void ActivateCompleted(IActivateAudioInterfaceAsyncOperation op)
        {
            op.GetActivateResult(out int hr, out object obj);
            if (hr != 0) Done.TrySetException(new COMException("activation failed", hr));
            else Done.TrySetResult((IAudioClient)obj);
        }
    }

    public static int Run(int pid, bool include, int rate, Stream stdout, ManualResetEventSlim stop)
    {
        var p = new ActivationParams { ActivationType = 1, TargetProcessId = pid, ProcessLoopbackMode = include ? 0 : 1 };
        IntPtr pParams = Marshal.AllocHGlobal(Marshal.SizeOf<ActivationParams>());
        IntPtr pVar = Marshal.AllocHGlobal(Marshal.SizeOf<PropVariantBlob>());
        try
        {
            Marshal.StructureToPtr(p, pParams, false);
            Marshal.StructureToPtr(new PropVariantBlob { vt = 65, cbSize = (uint)Marshal.SizeOf<ActivationParams>(), pBlobData = pParams }, pVar, false);
            var handler = new Handler();
            ActivateAudioInterfaceAsync(VirtualDevice, typeof(IAudioClient).GUID, pVar, handler, out _);
            var iac = handler.Done.Task.GetAwaiter().GetResult();
            using var client = new AudioClient(iac);
            // la cattura per processo non dà un formato di mix: lo si sceglie (PCM 16 bit stereo)
            var fmt = new WaveFormat(rate, 16, 2);
            client.Initialize(AudioClientShareMode.Shared,
                AudioClientStreamFlags.Loopback | AudioClientStreamFlags.EventCallback | AudioClientStreamFlags.AutoConvertPcm,
                2_000_000, 0, fmt, Guid.Empty);
            using var ev = new EventWaitHandle(false, EventResetMode.AutoReset);
            client.SetEventHandle(ev.SafeWaitHandle.DangerousGetHandle());
            var cap = client.AudioCaptureClient;
            Console.Error.WriteLine($"RATE {rate}");
            Console.Error.Flush();
            client.Start();
            var buf = new byte[rate * fmt.BlockAlign];
            while (!stop.IsSet)
            {
                ev.WaitOne(200);
                int packet = cap.GetNextPacketSize();
                while (packet > 0)
                {
                    IntPtr data = cap.GetBuffer(out int frames, out AudioClientBufferFlags flags);
                    int bytes = frames * fmt.BlockAlign;
                    if (bytes > buf.Length) buf = new byte[bytes];
                    if ((flags & AudioClientBufferFlags.Silent) != 0) Array.Clear(buf, 0, bytes);
                    else Marshal.Copy(data, buf, 0, bytes);
                    cap.ReleaseBuffer(frames);
                    try { Convert.Write(stdout, buf, bytes, fmt); }
                    catch (IOException) { stop.Set(); break; }
                    packet = cap.GetNextPacketSize();
                }
            }
            client.Stop();
            return 0;
        }
        finally
        {
            Marshal.FreeHGlobal(pParams);
            Marshal.FreeHGlobal(pVar);
        }
    }
}
