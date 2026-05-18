"""Generate simple demo audio files for testing the platform."""

import os
import struct
import math
import random

SAMPLE_RATE = 16000
DURATION = 2.5  # seconds
NUM_SAMPLES = 5
SYSTEMS = ['system_a', 'system_b']


def write_wav(filepath, samples, sample_rate=16000):
    """Write 16-bit mono WAV file."""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    num_samples = len(samples)
    data_size = num_samples * 2  # 16-bit = 2 bytes

    with open(filepath, 'wb') as f:
        # RIFF header
        f.write(b'RIFF')
        f.write(struct.pack('<I', 36 + data_size))
        f.write(b'WAVE')
        # fmt chunk
        f.write(b'fmt ')
        f.write(struct.pack('<I', 16))  # chunk size
        f.write(struct.pack('<H', 1))   # PCM
        f.write(struct.pack('<H', 1))   # mono
        f.write(struct.pack('<I', sample_rate))
        f.write(struct.pack('<I', sample_rate * 2))  # byte rate
        f.write(struct.pack('<H', 2))   # block align
        f.write(struct.pack('<H', 16))  # bits per sample
        # data chunk
        f.write(b'data')
        f.write(struct.pack('<I', data_size))
        for s in samples:
            clamped = max(-32768, min(32767, int(s * 32767)))
            f.write(struct.pack('<h', clamped))


def generate_tone(freq, duration, sample_rate=16000, amplitude=0.3):
    """Generate a sine wave tone."""
    n = int(duration * sample_rate)
    return [amplitude * math.sin(2 * math.pi * freq * t / sample_rate) for t in range(n)]


def generate_noise(duration, sample_rate=16000, amplitude=0.1):
    """Generate white noise."""
    n = int(duration * sample_rate)
    return [amplitude * (random.random() * 2 - 1) for _ in range(n)]


def mix(a, b):
    """Mix two sample lists."""
    length = min(len(a), len(b))
    return [a[i] + b[i] for i in range(length)]


def main():
    base_dir = os.path.join(os.path.dirname(__file__), '..', 'experiments', 'demo_experiment', 'audio')

    # Different audio "quality" profiles per system
    configs = {
        'system_a': {'noise_amp': 0.02, 'tone_amp': 0.4},
        'system_b': {'noise_amp': 0.08, 'tone_amp': 0.25},
    }

    freqs = [440, 523, 330, 392, 262]  # A4, C5, E4, G4, C4

    for system in SYSTEMS:
        cfg = configs[system]
        for i in range(NUM_SAMPLES):
            tone = generate_tone(freqs[i], DURATION, SAMPLE_RATE, cfg['tone_amp'])
            noise = generate_noise(DURATION, SAMPLE_RATE, cfg['noise_amp'])
            audio = mix(tone, noise)

            filepath = os.path.join(base_dir, system, f'sample_{i+1:02d}.wav')
            write_wav(filepath, audio, SAMPLE_RATE)
            print(f'Generated: {filepath}')

    print('Done! Demo audio files generated.')


if __name__ == '__main__':
    main()
