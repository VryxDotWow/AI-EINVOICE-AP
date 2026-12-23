class AgentBrain:
    def summarize_measurement(self, frequency_hz: float, peak_hz: float | None = None) -> str:
        if peak_hz is None:
            return f"Reference tone selected at {frequency_hz:.1f} Hz. No measured resonance result is available."
        return f"Measured spectral peak estimate: {peak_hz:.1f} Hz. Confirm with calibrated instrumentation."
