const MAX_IMAGE_SIDE = 1280
const JPEG_QUALITY = 0.80
const MAX_RAW_IMAGE_BYTES = 10 * 1024 * 1024
const MAX_UPLOAD_BYTES = 2 * 1024 * 1024

function sizeError(code) {
  return Object.assign(new Error(code), { code })
}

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
  // PDFs are never re-encoded; validate their actual upload size.
  if (file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')) {
    if (file.size > MAX_UPLOAD_BYTES) throw sizeError('upload_too_large')
    return file
  }

  // A raw phone photo may exceed the upload limit, but never decode >10 MB.
  if (file.size > MAX_RAW_IMAGE_BYTES) throw sizeError('raw_image_too_large')
  const image = await decodeImage(file)
  const longestSide = Math.max(image.naturalWidth, image.naturalHeight)
  if (!longestSide) throw new Error('Image has no readable dimensions')

  // Always encode images as JPEG so state and FormData hold the same file.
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
    if (blob.size > MAX_UPLOAD_BYTES) throw sizeError('upload_too_large')
    const filename = `${file.name.replace(/\.[^.]+$/, '')}.jpg`
    return new File([blob], filename, { type: 'image/jpeg', lastModified: file.lastModified })
  } finally {
    canvas.width = 0
    canvas.height = 0
  }
}
