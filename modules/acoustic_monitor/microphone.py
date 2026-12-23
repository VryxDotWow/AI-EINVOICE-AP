def list_input_devices():
    try:
        import sounddevice as sd
        return sd.query_devices()
    except Exception:
        return []
