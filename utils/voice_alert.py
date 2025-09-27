# utils/voice_alert.py
import pyttsx3

engine = pyttsx3.init()

def speak(text):
    """
    Speak the given text aloud using TTS.
    """
    engine.say(text)
    engine.runAndWait()
