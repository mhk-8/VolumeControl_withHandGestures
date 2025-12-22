import cv2
import math
import time
import numpy as np
import streamlit as st
import mediapipe as mp
from ctypes import cast, POINTER
from comtypes import CLSCTX_ALL, CoInitialize
from comtypes.client import CreateObject
from pycaw.pycaw import IAudioEndpointVolume, IMMDeviceEnumerator

# ==========================================
# 1. PAGE CONFIGURATION
# ==========================================
st.set_page_config(layout="wide", page_title="Hand Gesture Mic Control")
# --- CUSTOM CSS FOR THEME ---
st.markdown("""
    <style>
    /* 1. Main Background - Pitch Black */
    .stApp {
        background-color: #050505;
    }
    
    /* 2. Sidebar Background - Dark Grey with Border */
    [data-testid="stSidebar"] {
        background-color: #111111;
        border-right: 1px solid #333333;
    }
    
    /* 3. Text Styling - White & Monospace (Tech look) */
    h1, h2, h3, h4, h5, p, span, div, label {
        color: #e0e0e0 !important;
        font-family: 'Courier New', Courier, monospace !important;
    }
    
    /* 4. Neon Green Metrics (The numbers) */
    [data-testid="stMetricValue"] {
        color: #00FF41 !important; /* Matrix Green */
        text-shadow: 0 0 5px #00FF41;
    }
    [data-testid="stMetricLabel"] {
        color: #aaaaaa !important;
    }
    
    /* 5. Custom Buttons */
    div.stButton > button {
        background-color: #000000;
        color: #00FF41;
        border: 1px solid #00FF41;
        border-radius: 4px;
        transition: all 0.3s ease;
    }
    div.stButton > button:hover {
        background-color: #00FF41;
        color: #000000;
        box-shadow: 0 0 10px #00FF41;
    }
    
    /* 6. Success/Error Messages */
    .stAlert {
        background-color: #222;
        border: 1px solid #555;
    }
    </style>
""", unsafe_allow_html=True)
# --- TUNING PARAMETERS ---
# We use a RATIO: (3D Pinch Distance) / (3D Hand Scale)
# Typical Ratio values:
# Touching: ~0.15 to 0.20
# Spread: > 1.0
DEFAULT_PINCH_THRESHOLD = 0.20  # Ratio below this is "Mute"
MIN_RATIO = 0.20                # 0% Volume Ratio
MAX_RATIO = 1.30                # 100% Volume Ratio
SMOOTHING = 3                   # Smoothing factor

# Load MediaPipe
@st.cache_resource
def load_mediapipe():
    mp_hands = mp.solutions.hands
    hands = mp_hands.Hands(
        static_image_mode=False,
        model_complexity=0,      # "Lite" model for FPS boost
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
# 2. SIDEBAR SETTINGS
# ==========================================
with st.sidebar:
    st.header("Settings")
    cam_index = st.selectbox("Select Camera Index", [0, 1, 2], index=0)
    
    # PINCH THRESHOLD SLIDER (Adjusted for Ratio)
    st.markdown("### Sensitivity")
    pinch_threshold = st.slider("Pinch Threshold (Ratio)", 0.1, 0.4, DEFAULT_PINCH_THRESHOLD, 0.01)
    
    st.markdown("---")
    st.header("Manual Controls")
    
    # MANUAL VOLUME SLIDER
    def set_manual_volume():
        val = st.session_state.manual_vol_slider
        vc = get_mic_interface()
        if vc:
            try:
                vc.SetMasterVolumeLevelScalar(val / 100.0, None)
            except: pass

    st.slider(
        "Set Mic Volume", 
        min_value=0, 
        max_value=100, 
        value=50, 
        step=5, 
        key="manual_vol_slider",
        on_change=set_manual_volume
    )

# ==========================================
# 3. HEADER & LAYOUT
# ==========================================

# Layout for Title (Center) and Image (Right)
col_h1, col_h2 = st.columns([5, 1])

with col_h1:
    # CENTERED TITLE
    st.markdown("<h1 style='text-align: center;'>Gesture Volume: Volume Control with Hand Gestures</h1>", unsafe_allow_html=True)
  
    st.markdown("<h5 style='text-align: center;'>TEAM : HARI KRISHNA, SATVIKA, KARTHIKA, RISHITHA</h5>", unsafe_allow_html=True)

with col_h2:
    # TOP RIGHT IMAGE
    st.image("https://www.computervision.zone/wp-content/uploads/2021/06/65.jpg", width=200)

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
    dist_metric = st.empty()
    status_msg = st.empty()

    if not st.session_state.run_camera:
        status_msg.info("Camera is OFF.")

with col2:
    st.subheader("Live Feed")
    video_container = st.empty()

# ==========================================
# 4. HIGH-PERFORMANCE LOOP
# ==========================================

if st.session_state.run_camera:
    cap = cv2.VideoCapture(cam_index)
    
    # Initialize FPS variables
    pTime = 0
    cTime = 0
    
    if not cap.isOpened():
        st.error("Could not open camera.")
        st.session_state.run_camera = False
    else:
        # Get Audio Interface ONCE
        vc = get_mic_interface()
        
        while st.session_state.run_camera:
            ret, frame = cap.read()
            if not ret: break
            
            # FPS BOOST: Resize frame
            frame = cv2.resize(frame, (640, 480))
            
            # Preprocessing
            frame = cv2.flip(frame, 1)
            h, w, _ = frame.shape
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            
            # Inference
            results = hands.process(rgb_frame)
            
            current_ratio = 0.0
            is_pinched = False
            current_vol_per = 0 
            
            if results.multi_hand_landmarks:
                for hand_lms in results.multi_hand_landmarks:
                    mp_draw.draw_landmarks(frame, hand_lms, mp.solutions.hands.HAND_CONNECTIONS)
                    
                    # Landmarks
                    p4 = hand_lms.landmark[4]  # Thumb Tip
                    p8 = hand_lms.landmark[8]  # Index Tip
                    p0 = hand_lms.landmark[0]  # Wrist
                    p9 = hand_lms.landmark[9]  # Middle Finger MCP (Knuckle)

                    # Yellow Line (Wrist to Middle Knuckle)
                    x0, y0 = int(p0.x * w), int(p0.y * h)
                    x9, y9 = int(p9.x * w), int(p9.y * h)
                    cv2.line(frame, (x0, y0), (x9, y9), (255, 0, 0), 2)

                    # --- IMPROVED LOGIC: 3D RATIO ---
                    # 1. 3D Pinch Distance (Thumb Tip to Index Tip)
                    pinch_dist_3d = math.sqrt(
                        (p8.x - p4.x)**2 + 
                        (p8.y - p4.y)**2 + 
                        (p8.z - p4.z)**2
                    )

                    # 2. 3D Scale Distance (Wrist to Middle Knuckle)
                    # This length is physically constant on your hand.
                    scale_dist_3d = math.sqrt(
                        (p9.x - p0.x)**2 + 
                        (p9.y - p0.y)**2 + 
                        (p9.z - p0.z)**2
                    )
                    
                    if scale_dist_3d < 0.01: scale_dist_3d = 0.01
                    
                    # 3. Normalized Ratio
                    # This Ratio is invariant to Rotation (mostly) and Scale (Distance)
                    ratio = pinch_dist_3d / scale_dist_3d
                    current_ratio = ratio

                    # Visuals for Thumb-Index
                    x4, y4 = int(p4.x * w), int(p4.y * h)
                    x8, y8 = int(p8.x * w), int(p8.y * h)
                    cx, cy = (x4 + x8) // 2, (y4 + y8) // 2
                    
                    cv2.line(frame, (x4, y4), (x8, y8), (255, 0, 255), 3)

                    if vc:
                        try:
                            # --- CONTROL LOGIC ---
                            # Use Ratio for consistent control regardless of distance/angle
                            if ratio <= pinch_threshold:
                                # MUTE
                                cv2.circle(frame, (cx, cy), 15, (0, 0, 255), cv2.FILLED)
                                cv2.putText(frame, "MUTED", (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 3)
                                
                                if not vc.GetMute():
                                    vc.SetMute(1, None)
                                is_pinched = True
                                current_vol_per = 0
                            else:
                                # UNMUTE & ADJUST VOLUME
                                if vc.GetMute():
                                    vc.SetMute(0, None)
                                is_pinched = False
                                
                                # Map Ratio to Volume
                                vol_per = np.interp(ratio, [MIN_RATIO, MAX_RATIO], [0, 100])
                                vol_per = SMOOTHING * round(vol_per / SMOOTHING)
                                vc.SetMasterVolumeLevelScalar(vol_per / 100, None)
                                current_vol_per = int(vol_per)
                        except: pass

            # --- VISUAL: FPS (TOP RIGHT) ---
            cTime = time.time()
            fps = 1 / (cTime - pTime) if (cTime - pTime) > 0 else 0
            pTime = cTime
            fps = fps*2
            cv2.putText(frame, f'FPS: {int(fps)}', (w - 180, 40), cv2.FONT_HERSHEY_PLAIN, 2, (255, 0, 0), 2)

            # --- VISUAL: Volume (TOP RIGHT) ---
            if not is_pinched:
                cv2.putText(frame, f'Vol: {current_vol_per}%', (w - 180, 80), cv2.FONT_HERSHEY_PLAIN, 2, (0, 255, 0), 2)

            # Update UI
            if vc:
                try:
                    curr_vol = int(vc.GetMasterVolumeLevelScalar() * 100)
                    vol_metric.metric("Mic Volume", f"{curr_vol}%")
                except: pass
            
            dist_metric.metric("Hand Ratio (3D)", f"{current_ratio:.3f}")
            
            if is_pinched:
                status_msg.error("MICROPHONE IS MUTED")
            else:
                status_msg.success("MICROPHONE IS UNMUTED")

            # Display Video
            video_container.image(frame, channels="BGR", width=600)

        cap.release()
        cv2.destroyAllWindows()
        st.write("Stopped.")