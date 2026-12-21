#if UNITY_EDITOR
using UnityEditor;
using UnityEngine;

namespace LocalPixelOffice.Unity.Editor
{
    /// <summary>
    /// PixelOffice 폴더의 PNG를 픽셀 아트 규격(Point, No Compression, PPU=16)으로 자동 임포트
    /// Auto-configure PixelOffice PNG textures as crisp pixel-art sprites.
    /// </summary>
    public class PixelTextureImporter : AssetPostprocessor
    {
        private void OnPreprocessTexture()
        {
            if (!assetPath.Contains("Resources/PixelOffice/"))
            {
                return;
            }
            var importer = (TextureImporter)assetImporter;
            importer.textureType = TextureImporterType.Sprite;
            // NEON OFFICE small/iso는 48px=1타일, 기존 픽셀 캐릭터는 16px=1타일
            // NEON OFFICE small/iso uses 48px per tile; legacy characters use 16px
            importer.spritePixelsPerUnit = assetPath.Contains("/neon/") ? 48f : 16f;
            importer.filterMode = FilterMode.Point;
            importer.textureCompression = TextureImporterCompression.Uncompressed;
            importer.mipmapEnabled = false;
            importer.isReadable = true;
        }
    }
}
#endif
