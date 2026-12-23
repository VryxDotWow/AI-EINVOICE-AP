import streamlit as st

def initialize_state():
    defaults = {
        "frequency": 440.0,
        "waveform": "Sine",
        "glass_type": "Champagne glass",
        "animal_events": [],
        "experiment_log": [],
        "last_tone": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
