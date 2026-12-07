const MAX_IMAGE_SIDE = 1400
const JPEG_QUALITY = 0.85

function decodeImage(file) {
  const objectUrl = URL.createObjectURL(file)

  return new Promise((resolve, reject) => {
    const image = new Image()
    image.onload = () => {
      URL.revokeObjectURL(objectUrl)
      resolve(image)
    }
    image.onerror = () => {
      URL.revokeObjectURL(objectUrl)
      reject(new Error('Image decoding failed'))
    }
    image.src = objectUrl
  })
}

function canvasToJpeg(canvas) {
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (blob) resolve(blob)
      else reject(new Error('Image conversion failed'))
    }, 'image/jpeg', JPEG_QUALITY)
  })
}

export async function prepareUploadFile(file) {
  // Keep PDFs byte-for-byte intact; the backend handles their pages.
  if (file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')) {
    return file
  }

  const image = await decodeImage(file)
  const longestSide = Math.max(image.naturalWidth, image.naturalHeight)
  if (!longestSide) throw new Error('Image has no readable dimensions')

  // WebP needs JPEG conversion even when small: FastAPI does not accept .webp.
  const isWebp = file.type === 'image/webp' || file.name.toLowerCase().endsWith('.webp')
  if (longestSide <= MAX_IMAGE_SIDE && !isWebp) return file

  const scale = Math.min(1, MAX_IMAGE_SIDE / longestSide)
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(image.naturalWidth * scale))
  canvas.height = Math.max(1, Math.round(image.naturalHeight * scale))

  try {
    const context = canvas.getContext('2d')
    if (!context) throw new Error('Canvas is unavailable')
    // JPEG has no transparency; use white paper behind transparent PNG/WebP.
    context.fillStyle = '#ffffff'
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.drawImage(image, 0, 0, canvas.width, canvas.height)

    const blob = await canvasToJpeg(canvas)
    const filename = `${file.name.replace(/\.[^.]+$/, '')}.jpg`
    return new File([blob], filename, { type: 'image/jpeg', lastModified: file.lastModified })
  } finally {
    canvas.width = 0
    canvas.height = 0
  }
}
