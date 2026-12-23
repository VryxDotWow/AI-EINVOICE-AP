from modules.acoustic_monitor.microphone import list_input_devices

def microphone_status():
    return {"available_devices": list_input_devices()}
