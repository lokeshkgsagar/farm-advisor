/**
 * Client-side HTML5 Canvas image compression for low-bandwidth mobile uploads.
 * Resizes images proportionally so the longest dimension is at most 1280px
 * (without upscaling smaller images) and exports as JPEG at 0.82 quality.
 */

const DEFAULT_MAX_DIMENSION = 1280
const DEFAULT_JPEG_QUALITY = 0.82

function buildJpegFilename(originalName) {
  const base = (originalName || 'scan').replace(/\.[^/.]+$/, '').trim() || 'scan'
  return `${base}.jpg`
}

function loadImageElement(file) {
  return new Promise((resolve, reject) => {
    if (typeof URL === 'undefined' || typeof Image === 'undefined') {
      reject(new Error('Browser image APIs unavailable'))
      return
    }
    const objectUrl = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => {
      URL.revokeObjectURL(objectUrl)
      resolve(img)
    }
    img.onerror = () => {
      URL.revokeObjectURL(objectUrl)
      reject(new Error('Failed to decode image for compression'))
    }
    img.src = objectUrl
  })
}

/**
 * Compress and downscale an image File/Blob using an offscreen HTML5 <canvas>.
 * Falls back to the original file if canvas/image APIs are unavailable or fail.
 *
 * @param {File|Blob} file
 * @param {{ maxDimension?: number, quality?: number }} [options]
 * @returns {Promise<File|Blob>}
 */
export async function compressImage(
  file,
  { maxDimension = DEFAULT_MAX_DIMENSION, quality = DEFAULT_JPEG_QUALITY } = {}
) {
  if (!file || typeof document === 'undefined') {
    return file
  }

  let img
  try {
    img = await loadImageElement(file)
  } catch {
    return file
  }

  const naturalWidth = img.naturalWidth || img.width
  const naturalHeight = img.naturalHeight || img.height
  if (!naturalWidth || !naturalHeight) {
    return file
  }

  const longestSide = Math.max(naturalWidth, naturalHeight)
  const scale = longestSide > maxDimension ? maxDimension / longestSide : 1
  const targetWidth = Math.max(1, Math.round(naturalWidth * scale))
  const targetHeight = Math.max(1, Math.round(naturalHeight * scale))

  const canvas = document.createElement('canvas')
  canvas.width = targetWidth
  canvas.height = targetHeight

  const ctx = canvas.getContext('2d')
  if (!ctx) {
    return file
  }

  // Fill white background so transparent PNGs encode cleanly as JPEG
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(0, 0, targetWidth, targetHeight)
  ctx.imageSmoothingEnabled = true
  ctx.imageSmoothingQuality = 'high'
  ctx.drawImage(img, 0, 0, targetWidth, targetHeight)

  const blob = await new Promise((resolve) => {
    if (typeof canvas.toBlob !== 'function') {
      resolve(null)
      return
    }
    canvas.toBlob((outBlob) => resolve(outBlob), 'image/jpeg', quality)
  })

  if (!blob) {
    return file
  }

  const isAlreadyCompactJpeg =
    scale === 1 && file.type === 'image/jpeg' && typeof file.size === 'number' && blob.size >= file.size
  if (isAlreadyCompactJpeg) {
    return file
  }

  const jpegName = buildJpegFilename(file.name)
  if (typeof File !== 'undefined') {
    return new File([blob], jpegName, {
      type: 'image/jpeg',
      lastModified: Date.now(),
    })
  }
  return blob
}

export default compressImage
