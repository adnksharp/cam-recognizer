# cam-recognizer

Reconocimiento de objetos usando OpenCV, PySide6, express y PostgreSQL.

![preview](preview.png)

```mermaid
flowchart TB
    DEV["Cámara (/dev/video0 - 4)"]

    subgraph CAM["mod/cam.py (CameraMonitor)"]
        C_SCAN["Escaneo y captura MJPEG"]
    end

    subgraph SRV["server/app.js (Express :3000)"]
        S_CAM["CAMERA (id, status, name, image, gray, hsv, process)"]
        S_COL["COLOR_RULES"]
        S_OBJ["OBJECT_RULES"]
        S_META["META (timestamp, total, counts, elements)"]
    end

    subgraph REC["mod/recognizer.py (ColorRecognizerService)"]
        R_PROC["Procesamiento OpenCV (CPU/CUDA)"]
    end

    subgraph UI["app.py (CameraViewer / PySide6)"]
        U_SUB["CameraSubscriberThread (polling)"]
        U_WIN["Interfaz de usuario (pestañas y visor)"]
    end

    DEV -->|"VideoCapture MJPEG"| C_SCAN
    C_SCAN -->|"POST /camera/id, /status, /name"| S_CAM
    C_SCAN -->|"POST /camera/image (JPEG)"| S_CAM

    S_CAM -->|"GET /camera/image"| R_PROC
    S_COL -->|"GET /recognizer/colors"| R_PROC
    S_OBJ -->|"GET /recognizer/objects y /:key/image"| R_PROC

    R_PROC -->|"POST /camera/gray, /hsv, /process"| S_CAM
    R_PROC -->|"POST /meta"| S_META

    S_CAM -->|"GET /camera/state y vista activa"| U_SUB
    S_META -->|"GET /meta"| U_SUB
    U_SUB -->|"Signals (state, frame, meta)"| U_WIN

    S_COL -.->|"GET /recognizer/colors (inicio)"| U_WIN
    S_OBJ -.->|"GET /recognizer/objects y /:key/image (inicio)"| U_WIN
    U_WIN -->|"POST / DELETE /recognizer/colors"| S_COL
    U_WIN -->|"POST / DELETE /recognizer/objects/:key"| S_OBJ
```

## Requisitos

- [git](https://git-scm.com/install/windows)
- [node.js](https://nodejs.org/en/download/)
- [Python](https://www.python.org/downloads/windows/)
- [pip](https://pip.pypa.io/en/stable/installation/)
- [OpenCV](https://pypi.org/project/opencv-python/) (recomendado [OpenCV-contrib](https://docs.opencv.org/5.0/tutorials/introduction/general_install/general_install.html))

## Instalación

1. Clonar el repositorio:

```bash
git clone https://github.com/adnksharp/cam-recognizer.git
```

2. Instalar las dependencias de Python:

```bash
pip install -r requirements.txt
```

3. Instalar dependencias de Node.js:

```bash
cd server
npm install
cd ..
```

## Iniciar el servidor

Dentro de la carpeta `server` del proyecto ejecutar:

```bash
npm run test
```

## Lanzar la aplicación

Dentro de la carpeta del proyecto ejecutar:

```bash
python app.py
```

## Scripts

### Cámara

Para conectarse a la cámara, dentro de la carpeta `mod` del proyecto, abrir la terminal y ejecutar:

```bash
python cam.py
```

### Recognizer

Para iniciar el reconocimiento de objetos, dentro de la carpeta `mod` del proyecto ejecutar:

```bash
python recognizer.py
```

