import streamlit as st
import numpy as np
import plotly.graph_objects as go

from app.session_manager import initialize_state
from app.navigation import PAGES
from modules.frequency_generator.generator import generate_wave
from modules.glass_resonance.glass_profiles import GLASS_PROFILES
from modules.animal_protection.humane_deterrence import humane_guidance
from modules.reporting.experiment_reports import add_event


def card(title, body, icon=""):
    st.markdown(
        f'<div class="gold-card"><div class="card-heading">{icon} {title}</div>'
        f'<div class="card-copy">{body}</div></div>',
        unsafe_allow_html=True,
    )


def header():
    left, right = st.columns([5, 1])
    with left:
        st.markdown(
            '<div class="brand-row"><span class="brand-mark">◉</span>'
            '<span><div class="brand">DECIBELS AI</div>'
            '<div class="subbrand">ACOUSTIC RESONANCE & ANIMAL PROTECTION SYSTEM</div></span></div>',
            unsafe_allow_html=True,
        )
    with right:
        st.markdown('<div class="vryx">VRYX<br><small>AI ASSISTANT</small></div>', unsafe_allow_html=True)
    st.markdown('<div class="gold-rule"></div>', unsafe_allow_html=True)


def _go_to_page(page):
    # Streamlit executes callbacks before rebuilding widgets on the next rerun.
    st.session_state['nav_page'] = page


def render_dashboard():
    initialize_state()
    header()

    page = st.radio(
        "Main navigation",
        PAGES,
        horizontal=True,
        label_visibility="collapsed",
        key="nav_page",
    )

    if page == "Dashboard":
        render_home()
    elif page == "Glass Lab":
        render_glass()
    elif page == "Animals":
        render_animals()
    elif page == "Frequency":
        render_frequency()
    elif page == "Monitor":
        render_monitor()
    else:
        render_reports()


def render_home():
    st.markdown('<div class="section-title">Research Command Center</div>', unsafe_allow_html=True)

    m1, m2, m3 = st.columns(3)
    m1.metric("Tone reference", f'{st.session_state.frequency:.0f} Hz')
    m2.metric("Glass profiles", len(GLASS_PROFILES))
    m3.metric("Animal events", len(st.session_state.animal_events))

    hero1, hero2 = st.columns(2)
    with hero1:
        card("GLASS RESONANCE LAB",
             "Champagne glass • Drinking glass • Thick glass • Glass panel • Wall window",
             "♢")
    with hero2:
        card("ANIMAL PROTECTION",
             "Dogs • Cats • Mice • Rats • Wildlife — detection and humane protection",
             "♧")

    b1, b2 = st.columns(2)
    with b1:
        st.button(
            "♢  GLASS EXPERIMENT",
            key="home_glass",
            use_container_width=True,
            on_click=_go_to_page,
            args=("Glass Lab",),
        )
    with b2:
        st.button(
            "♧  ANIMAL PROTECTION",
            key="home_animals",
            use_container_width=True,
            on_click=_go_to_page,
            args=("Animals",),
        )

    st.markdown('<div class="section-title">Glass Resonance Laboratory</div>', unsafe_allow_html=True)
    left, right = st.columns([1, 2], gap="medium")
    with left:
        st.markdown('<div class="panel-title">SELECT GLASS TYPE</div>', unsafe_allow_html=True)
        choice = st.selectbox("Glass specimen", list(GLASS_PROFILES.keys()), label_visibility="collapsed")
        st.session_state.glass_type = choice
        st.caption(GLASS_PROFILES[choice]["description"])
        st.markdown('<div class="small-note">Choose a specimen to prepare a non-destructive acoustic observation.</div>', unsafe_allow_html=True)
    with right:
        render_generator_panel(compact=True)

    st.markdown('<div class="section-title">Live Response & Research Results</div>', unsafe_allow_html=True)
    r1, r2 = st.columns(2)
    with r1:
        st.markdown('<div class="panel-title">LIVE RESPONSE · WAVEFORM</div>', unsafe_allow_html=True)
        data, sr = generate_wave(float(st.session_state.frequency), st.session_state.waveform, 0.025, gain=0.04)
        fig = go.Figure(go.Scatter(y=data[:min(700, len(data))], mode="lines",
                                   line=dict(color="#f3c94f", width=2), name="Generated waveform"))
        fig.update_layout(template="plotly_dark", height=190, margin=dict(l=8,r=8,t=10,b=8),
                          paper_bgcolor="#080808", plot_bgcolor="#080808",
                          xaxis_title="Samples", yaxis_title="Amplitude")
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        st.caption("Illustrative generated signal; not a glass vibration measurement.")
    with r2:
        st.markdown('<div class="panel-title">RESONANCE OBSERVATION</div>', unsafe_allow_html=True)
        st.metric("Detected resonance", "Not measured")
        st.metric("Vibration amplitude", "Sensor not connected")
        st.metric("Sound pressure", "Not calibrated")
        st.caption("No live microphone or vibration sensor reading is currently available.")

    st.markdown('<div class="section-title">Animal Protection · Quick Monitor</div>', unsafe_allow_html=True)
    a1, a2, a3 = st.columns(3)
    for col, animal, glyph in [(a1, "Dog", "🐕"), (a2, "Cat", "🐈"), (a3, "Mouse / Rat", "🐁")]:
        with col:
            card(f"{glyph} {animal}", "Presence monitoring and humane response guidance")
    st.info("Animal protection uses detection, alerts, lighting and physical exclusion guidance. No animal-directed ultrasonic or distress-inducing sound is generated.")


def render_generator_panel(compact=False):
    st.markdown('<div class="panel-title">FREQUENCY GENERATOR</div>', unsafe_allow_html=True)
    f1, f2, f3 = st.columns([1, 3, 1])
    with f1:
        if st.button("−", key=f"freq_minus_{compact}", use_container_width=True):
            st.session_state.frequency = max(20.0, float(st.session_state.frequency) - 1)
            st.rerun()
    with f2:
        freq = st.number_input("Frequency (Hz)", min_value=20.0, max_value=20000.0,
                               value=float(st.session_state.frequency), step=1.0,
                               label_visibility="collapsed", key=f"freq_input_{compact}")
        st.session_state.frequency = freq
    with f3:
        if st.button("+", key=f"freq_plus_{compact}", use_container_width=True):
            st.session_state.frequency = min(20000.0, float(st.session_state.frequency) + 1)
            st.rerun()

    presets = st.columns(5)
    for col, val in zip(presets, [110, 256, 440, 512, 1000]):
        with col:
            if st.button(f"{val} Hz", key=f"preset_{val}_{compact}", use_container_width=True):
                st.session_state.frequency = float(val)
                st.rerun()

    waveform = st.selectbox("Waveform", ["Sine", "Square", "Triangle", "Sawtooth"],
                            key=f"wave_{compact}")
    st.session_state.waveform = waveform
    duration = st.slider("Preview duration (seconds)", 1, 5, 2, key=f"duration_{compact}")
    if st.button("▶  GENERATE SAFE PREVIEW", key=f"generate_{compact}", use_container_width=True):
        import os, tempfile, soundfile as sf
        samples, sample_rate = generate_wave(freq, waveform, duration, gain=0.04)
        path = os.path.join(tempfile.gettempdir(), "decibels_preview.wav")
        sf.write(path, samples, sample_rate)
        st.session_state.last_tone = path
        st.success("Low digital-gain preview created.")
    if st.session_state.get("last_tone"):
        st.audio(st.session_state.last_tone)


def render_frequency():
    st.markdown('<div class="section-title">Frequency Generator</div>', unsafe_allow_html=True)
    render_generator_panel()
    st.caption("Digital output gain is not a calibrated dB SPL limit. Begin at low volume and never direct sound at people or animals.")


def render_glass():
    st.markdown('<div class="section-title">Glass Resonance Laboratory</div>', unsafe_allow_html=True)
    left, right = st.columns([1, 2])
    with left:
        choice = st.selectbox("Select glass type", list(GLASS_PROFILES.keys()))
        st.session_state.glass_type = choice
        card("SPECIMEN PROFILE", GLASS_PROFILES[choice]["description"])
    with right:
        render_generator_panel(compact=True)
    st.markdown('<div class="panel-title">MEASUREMENT STATUS</div>', unsafe_allow_html=True)
    x, y, z = st.columns(3)
    x.metric("Resonant frequency", "Not measured")
    y.metric("Vibration", "Sensor not connected")
    z.metric("Sound pressure", "Not calibrated")
    st.warning("Use low-level, non-destructive test tones only. A microphone estimates acoustic response; quantitative glass displacement requires a suitable contact sensor or laser vibrometer.")
    notes = st.text_area("Experiment notes", placeholder="Record specimen dimensions, thickness, mounting, fill level and observations.")
    if st.button("SAVE GLASS OBSERVATION", use_container_width=True):
        st.session_state.experiment_log.append({
            "object": choice, "frequency_hz": float(st.session_state.frequency), "notes": notes
        })
        st.success("Observation saved to this session.")


def render_animals():
    st.markdown('<div class="section-title">Animal Detection & Humane Protection</div>', unsafe_allow_html=True)
    st.warning("This module does not generate ultrasonic or distress-inducing sounds.")
    c1, c2 = st.columns(2)
    with c1:
        species = st.selectbox("Observed animal", ["Dog", "Cat", "Mouse", "Rat", "Other wildlife"])
        location = st.text_input("Location", placeholder="Garden, warehouse, storage room...")
    with c2:
        observation = st.selectbox("Observation source", ["Seen by user", "Camera observation", "Sound heard", "Tracks / signs"])
        st.markdown('<div class="small-note">Camera recognition requires a separately validated model and connected camera.</div>', unsafe_allow_html=True)
    if st.button("LOG ANIMAL OBSERVATION", use_container_width=True):
        st.session_state.animal_events.append({
            "species": species, "location": location, "observation": observation
        })
        st.success("Animal observation logged.")
    card("HUMANE RESPONSE", humane_guidance(species))


def render_monitor():
    st.markdown('<div class="section-title">Acoustic Monitor</div>', unsafe_allow_html=True)
    a,b,c = st.columns(3)
    a.metric("Microphone", "Not connected")
    b.metric("Sound pressure", "Not calibrated")
    c.metric("Vibration sensor", "Not connected")
    st.info("Connect supported hardware and calibrate the measurement chain before relying on SPL or vibration readings.")
    st.caption("Digital dBFS and acoustic dB SPL are different measurements.")


def render_reports():
    st.markdown('<div class="section-title">Research Reports</div>', unsafe_allow_html=True)
    st.markdown("**Glass observations**")
    if st.session_state.experiment_log:
        st.dataframe(st.session_state.experiment_log, use_container_width=True)
    else:
        st.caption("No glass observations recorded.")
    st.markdown("**Animal observations**")
    if st.session_state.animal_events:
        st.dataframe(st.session_state.animal_events, use_container_width=True)
    else:
        st.caption("No animal observations recorded.")
