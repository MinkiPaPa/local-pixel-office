#if UNITY_EDITOR
using System.IO;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace LocalPixelOffice.Unity.Editor
{
    /// <summary>
    /// 아이소메트릭 씬 생성 및 python-app 연동 WebGL 빌드 메뉴
    /// Menu items to create the isometric scene and build WebGL into python-app.
    /// </summary>
    public static class IsometricSceneBuilder
    {
        private const string ScenePath = "Assets/Scenes/IsometricOffice.unity";

        // python-app/assets/unity_webgl 절대 경로 / Absolute WebGL output path for python-app
        private static string WebGLOutputDir
        {
            get
            {
                string projectDir = Directory.GetParent(Application.dataPath).FullName;
                string repoRoot = Directory.GetParent(projectDir).FullName;
                return Path.Combine(repoRoot, "python-app", "assets", "unity_webgl");
            }
        }

        // 로컬 http 서빙에 맞는 WebGL 설정 / WebGL settings compatible with plain-http loopback
        private static void ApplyWebGLPlayerSettings()
        {
            PlayerSettings.WebGL.template = "PROJECT:PixelOffice";
            // Brotli는 https에서만 브라우저가 해제하므로 Gzip 사용 / Brotli needs https; use Gzip
            PlayerSettings.WebGL.compressionFormat = WebGLCompressionFormat.Gzip;
            PlayerSettings.WebGL.decompressionFallback = false;
            PlayerSettings.runInBackground = true;
        }

        [MenuItem("LocalPixelOffice/Build Isometric Scene")]
        public static void BuildScene()
        {
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

            // 1. 카메라 구성 / Tokyo Night orthographic camera
            var camObj = new GameObject("Main Camera");
            camObj.tag = "MainCamera";
            var cam = camObj.AddComponent<Camera>();
            cam.orthographic = true;
            cam.orthographicSize = 5.5f;
            cam.clearFlags = CameraClearFlags.SolidColor;
            cam.backgroundColor = new Color(0.071f, 0.075f, 0.102f, 1.0f);
            camObj.transform.position = new Vector3(0f, -4.5f, -10f);
            var camCtrl = camObj.AddComponent<IsometricCameraController>();

            // 2. 브릿지 클라이언트 (index.html SendMessage 대상 이름 고정)
            // Bridge receiver; name must match SendMessage target in index.html
            var bridgeObj = new GameObject("UnityBridgeClient");
            var bridge = bridgeObj.AddComponent<UnityBridgeClient>();

            // 3. 아이소메트릭 오피스 매니저 / Isometric office manager
            var managerObj = new GameObject("IsometricOfficeManager");
            var manager = managerObj.AddComponent<IsometricOfficeManager>();
            manager.bridgeClient = bridge;
            manager.cameraController = camCtrl;

            // 4. 조명 / Directional light for primitive placeholders
            var lightObj = new GameObject("Directional Light");
            var light = lightObj.AddComponent<Light>();
            light.type = LightType.Directional;
            light.intensity = 0.9f;
            lightObj.transform.rotation = Quaternion.Euler(50f, -30f, 0f);

            if (!AssetDatabase.IsValidFolder("Assets/Scenes"))
            {
                AssetDatabase.CreateFolder("Assets", "Scenes");
            }
            EditorSceneManager.SaveScene(scene, ScenePath);

            // 5. 빌드 씬 목록 등록 / Register scene in build list
            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            ApplyWebGLPlayerSettings();

            Debug.Log("[LocalPixelOffice] Isometric scene created at " + ScenePath);
        }

        [MenuItem("LocalPixelOffice/Build WebGL to python-app")]
        public static void BuildWebGL()
        {
            // 외부에서 수정된 스크립트를 먼저 반영 (에디터/플레이어 클래스 구조 불일치 방지)
            // Import externally edited scripts first to avoid editor/player class layout mismatch
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
            if (EditorApplication.isCompiling)
            {
                Debug.LogWarning("[LocalPixelOffice] 스크립트 컴파일 중입니다. 완료 후 다시 빌드하세요. / Scripts are compiling; run the build again when done.");
                return;
            }
            if (EditorUtility.scriptCompilationFailed)
            {
                Debug.LogError("[LocalPixelOffice] 스크립트 컴파일 에러가 있어 빌드를 중단합니다. / Build aborted: fix script compile errors first.");
                return;
            }

            if (!File.Exists(ScenePath))
            {
                BuildScene();
            }
            ApplyWebGLPlayerSettings();

            string outDir = WebGLOutputDir;
            var options = new BuildPlayerOptions
            {
                scenes = new[] { ScenePath },
                locationPathName = outDir,
                target = BuildTarget.WebGL,
                options = BuildOptions.None,
            };
            BuildReport report = BuildPipeline.BuildPlayer(options);
            if (report.summary.result == BuildResult.Succeeded)
            {
                Debug.Log("[LocalPixelOffice] WebGL build succeeded: " + outDir);
            }
            else
            {
                Debug.LogError("[LocalPixelOffice] WebGL build failed: " + report.summary.result);
            }
        }
    }
}
#endif
