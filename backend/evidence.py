"""Memory-only rolling evidence and browser-compatible clip encoding."""
from bisect import bisect_right
from collections import deque
from pathlib import Path
import subprocess


class FrameBuffer:
    def __init__(self, window=22):
        self.window = window
        self.frames = deque(maxlen=400)  # runtime limits sampling to 12 FPS

    def append(self, timestamp, jpeg):
        self.frames.append((timestamp, jpeg))
        while self.frames[0][0] < timestamp - self.window:
            self.frames.popleft()

    def since(self, timestamp):
        return [frame for frame in self.frames if frame[0] >= timestamp - 1e-8]


def sample_frames(frames, limit=8):
    if not frames:
        return []
    count = min(limit, len(frames))
    start = frames[0][0]
    return [(round(t - start, 3), jpeg) for t, jpeg in
            (frames[round(i * (len(frames) - 1) / max(1, count - 1))] for i in range(count))]


def write_clip(path: Path, frames):
    import imageio_ffmpeg
    if not frames:
        raise ValueError("No captured frames")
    temporary = path.with_suffix(".partial.mp4")
    times = [t for t, _ in frames]
    fps = 12
    # Resample by capture timestamps so drops do not speed up the evidence.
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
               "-y", "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps),
               "-i", "pipe:0", "-an", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
               "-c:v", "libx264", "-threads", "2", "-preset", "veryfast",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(temporary)]
    try:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
            try:
                for n in range(round((times[-1] - times[0]) * fps) + 1):
                    idx = bisect_right(times, times[0] + n / fps + 1e-8) - 1
                    process.stdin.write(frames[idx][1])
            finally:
                process.stdin.close()
            if process.wait(timeout=45):
                raise RuntimeError("H.264 encoding failed")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
