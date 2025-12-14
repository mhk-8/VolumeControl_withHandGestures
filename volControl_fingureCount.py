import cv2
import math
import numpy as np
import streamlit as st
import mediapipe as mp
from ctypes import cast, POINTER
from comtypes import CLSCTX_ALL, CoInitialize
from comtypes.client import CreateObject
from pycaw.pycaw import IAudioEndpointVolume, IMMDeviceEnumerator

# ==========================================
# 1. SETUP & CONFIGURATION
# ==========================================

st.set_page_config(layout="wide", page_title="Finger Count Mic Control")

# Constants
# If (Tip-Wrist Distance) > (Scale * THRESHOLD), finger is OPEN.
# 1.3 means the tip must be significantly further than the knuckle to be "open".
OPEN_THRESHOLD_RATIO = 1.3  

# Load MediaPipe
@st.cache_resource
def load_mediapipe():
    mp_hands = mp.solutions.hands
    hands = mp_hands.Hands(
        static_image_mode=False,
        model_complexity=0,      # "Lite" model for speed
        max_num_hands=1,
        min_detection_confidence=0.7,
        min_tracking_confidence=0.7
    )
    mp_draw = mp.solutions.drawing_utils
    return hands, mp_draw

hands, mp_draw = load_mediapipe()

# --- AUDIO SETUP ---
def get_mic_interface():
    try:
        CoInitialize()
        CLSID_MMDeviceEnumerator = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
        enumerator = CreateObject(CLSID_MMDeviceEnumerator, interface=IMMDeviceEnumerator)
        device = enumerator.GetDefaultAudioEndpoint(1, 0) # 1=Mic
        interface = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(interface, POINTER(IAudioEndpointVolume))
    except:
        return None

# ==========================================
# 2. SIDEBAR
# ==========================================
with st.sidebar:
    st.header("Settings")
    cam_index = st.selectbox("Select Camera Index", [0, 1, 2], index=0)
    st.header("Manual Controls")
    
    def manual_change(change):
        vc = get_mic_interface()
        if vc:
            try:
                curr = vc.GetMasterVolumeLevelScalar()
                vc.SetMasterVolumeLevelScalar(min(max(curr + change, 0.0), 1.0), None)
            except: pass
            
    col_b1, col_b2 = st.columns(2)
    if col_b1.button("Vol +10%"): manual_change(0.1)
    if col_b2.button("Vol -10%"): manual_change(-0.1)

# ==========================================
# 3. HEADER & LAYOUT
# ==========================================
st.title("Microphone volume control: Finger Counter")
st.markdown("**MENTOR:** Dr. D. BHANU PRAKASH")
st.markdown("**TEAM B**")
st.markdown("*Members: HARI KRISHNA, SATVIKA, KARTHIKA, RISHITHA*")
st.markdown("---")

col1, col2 = st.columns([1, 1], gap="medium")

with col1:
    st.subheader("Dashboard")
    if 'run_camera' not in st.session_state:
        st.session_state.run_camera = False

    def toggle_camera_state():
        st.session_state.run_camera = not st.session_state.run_camera

    btn_text = "STOP CAMERA" if st.session_state.run_camera else "START CAMERA"
    st.button(btn_text, on_click=toggle_camera_state, type="primary")

    st.markdown("### Real-time Metrics")
    vol_metric = st.empty()
    finger_metric = st.empty()
    status_msg = st.empty()

    if not st.session_state.run_camera:
        status_msg.info("Camera is OFF.")

with col2:
    st.subheader("Live Feed")
    video_container = st.empty()

# ==========================================
# 4. MAIN LOOP
# ==========================================

if st.session_state.run_camera:
    cap = cv2.VideoCapture(cam_index)
    if not cap.isOpened():
        st.error("Could not open camera.")
        st.session_state.run_camera = False
    else:
        vc = get_mic_interface()
        
        # Mapping: Fingers -> Volume
        # 0 -> 0% (Mute), 1 -> 20%, ... 5 -> 100%
        VOLUME_MAP = {
            0: 0.0,
            1: 0.2,
            2: 0.4,
            3: 0.6,
            4: 0.8,
            5: 1.0
        }

        while st.session_state.run_camera:
            ret, frame = cap.read()
            if not ret: break
            
            frame = cv2.flip(frame, 1)
            h, w, _ = frame.shape
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = hands.process(rgb_frame)
            
            fingers_open_count = 0
            
            if results.multi_hand_landmarks:
                for hand_lms in results.multi_hand_landmarks:
                    mp_draw.draw_landmarks(frame, hand_lms, mp.solutions.hands.HAND_CONNECTIONS)
                    
                    # --- FINGER COUNTING LOGIC ---
                    
                    # 1. Get Wrist (0) and Middle Knuckle (9) for SCALE
                    wrist = hand_lms.landmark[0]
                    mid_mcp = hand_lms.landmark[9]
                    
                    # Scale Distance (Reference)
                    scale_dist = math.hypot(mid_mcp.x - wrist.x, mid_mcp.y - wrist.y)
                    if scale_dist < 0.01: scale_dist = 0.01

                    # 2. Define Finger Tip IDs
                    # Thumb(4), Index(8), Middle(12), Ring(16), Pinky(20)
                    tip_ids = [4, 8, 12, 16, 20]
                    fingers = []

                    # 3. Check each finger
                    for tip_id in tip_ids:
                        tip = hand_lms.landmark[tip_id]
                        
                        # Distance from Tip to Wrist
                        tip_wrist_dist = math.hypot(tip.x - wrist.x, tip.y - wrist.y)
                        
                        # Ratio Check
                        ratio = tip_wrist_dist / scale_dist
                        
                        # Special Logic for Thumb (since it moves sideways)
                        if tip_id == 4:
                            # Thumb is "open" if ratio > 1.0 (closer to standard)
                            # or check X-distance relative to wrist/knuckle
                            # Simplified: Just use the same ratio logic but slightly lower threshold
                            if ratio > 1.0: 
                                fingers.append(1)
                            else:
                                fingers.append(0)
                        else:
                            # Other fingers
                            if ratio > OPEN_THRESHOLD_RATIO:
                                fingers.append(1)
                            else:
                                fingers.append(0)

                    fingers_open_count = fingers.count(1)
                    
                    # --- VOLUME CONTROL ---
                    if vc:
                        try:
                            # Get target volume from map
                            target_vol = VOLUME_MAP.get(fingers_open_count, 0.0)
                            
                            # Apply Mute Logic
                            if fingers_open_count == 0:
                                if not vc.GetMute():
                                    vc.SetMute(1, None)
                                cv2.putText(frame, "MUTE", (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 3)
                            else:
                                if vc.GetMute():
                                    vc.SetMute(0, None)
                                vc.SetMasterVolumeLevelScalar(target_vol, None)
                                cv2.putText(frame, f"VOL: {int(target_vol*100)}%", (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 3)
                        except: pass

            # Update UI Metrics
            if vc:
                try:
                    curr_vol = int(vc.GetMasterVolumeLevelScalar() * 100)
                    vol_metric.metric("Mic Volume", f"{curr_vol}%")
                except: pass
            
            finger_metric.metric("Fingers Open", f"{fingers_open_count}")
            
            if fingers_open_count == 0:
                status_msg.error("Status: MUTED 🔇")
            else:
                status_msg.success(f"Status: {fingers_open_count} Fingers (Active)")

            video_container.image(frame, channels="BGR", width=500)

        cap.release()
        cv2.destroyAllWindows()
        st.write("Stopped.")