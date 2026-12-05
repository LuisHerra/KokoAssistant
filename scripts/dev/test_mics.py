import sounddevice as sd

print("Scanning for working input devices...")
devices = sd.query_devices()
working = []

for idx, dev in enumerate(devices):
    if dev.get("max_input_channels", 0) > 0:
        name = dev.get("name", "Unknown")
        sr = int(dev.get("default_samplerate", 44100))
        print(f"Testing [{idx}] {name} @ {sr}Hz...")
        try:
            stream = sd.InputStream(
                samplerate=sr,
                channels=1,
                dtype="int16",
                device=idx
            )
            stream.start()
            stream.stop()
            stream.close()
            print(f"  -> SUCCESS: [{idx}] {name}")
            working.append((idx, name, sr))
        except Exception as e:
            print(f"  -> FAILED: {e}")

print("\nWorking input devices:")
for w in working:
    print(w)
