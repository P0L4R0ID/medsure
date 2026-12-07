import assert from 'node:assert/strict'
import { test } from 'node:test'
import { prepareUploadFile } from './prepareUploadFile.js'

function mockBrowserImage({ width, height, decodeFails = false }) {
  const previousImage = globalThis.Image
  const previousDocument = globalThis.document
  const previousCreateObjectURL = URL.createObjectURL
  const previousRevokeObjectURL = URL.revokeObjectURL
  const revoked = []
  const drawnSizes = []
  const canvas = {
    width: 0,
    height: 0,
    getContext: () => ({
      fillRect() {},
      drawImage() { drawnSizes.push([canvas.width, canvas.height]) },
      set fillStyle(_value) {},
    }),
    toBlob(callback, type, quality) {
      assert.equal(type, 'image/jpeg')
      assert.equal(quality, 0.85)
      callback(new Blob(['jpeg bytes'], { type }))
    },
  }

  globalThis.Image = class {
    naturalWidth = width
    naturalHeight = height

    set src(_value) {
      if (decodeFails) this.onerror()
      else this.onload()
    }
  }
  globalThis.document = { createElement: () => canvas }
  URL.createObjectURL = () => 'blob:test-image'
  URL.revokeObjectURL = (url) => revoked.push(url)

  return {
    canvas,
    drawnSizes,
    revoked,
    restore() {
      globalThis.Image = previousImage
      globalThis.document = previousDocument
      URL.createObjectURL = previousCreateObjectURL
      URL.revokeObjectURL = previousRevokeObjectURL
    },
  }
}

test('PDFs remain byte-for-byte untouched', async () => {
  const pdf = new File(['pdf bytes'], 'bill.pdf', { type: 'application/pdf' })
  assert.equal(await prepareUploadFile(pdf), pdf)
})

test('large images are proportionally downscaled and uploaded as JPEG', async () => {
  const browser = mockBrowserImage({ width: 2800, height: 1400 })
  try {
    const image = new File(['png bytes'], 'bill.png', { type: 'image/png' })
    const prepared = await prepareUploadFile(image)
    assert.equal(prepared.name, 'bill.jpg')
    assert.equal(prepared.type, 'image/jpeg')
    assert.deepEqual(browser.drawnSizes, [[1400, 700]])
    assert.equal(browser.canvas.width, 0) // Canvas memory is released.
    assert.equal(browser.canvas.height, 0)
    assert.deepEqual(browser.revoked, ['blob:test-image'])
  } finally {
    browser.restore()
  }
})

test('small WebP images are converted to a backend-compatible JPEG', async () => {
  const browser = mockBrowserImage({ width: 900, height: 600 })
  try {
    const image = new File(['webp bytes'], 'bill.webp', { type: 'image/webp' })
    const prepared = await prepareUploadFile(image)
    assert.equal(prepared.name, 'bill.jpg')
    assert.equal(prepared.type, 'image/jpeg')
    assert.deepEqual(browser.drawnSizes, [[900, 600]])
  } finally {
    browser.restore()
  }
})

test('small JPEGs remain untouched after decoding', async () => {
  const browser = mockBrowserImage({ width: 1000, height: 700 })
  try {
    const image = new File(['jpeg bytes'], 'bill.jpg', { type: 'image/jpeg' })
    assert.equal(await prepareUploadFile(image), image)
    assert.deepEqual(browser.revoked, ['blob:test-image'])
  } finally {
    browser.restore()
  }
})

test('image decoding failure rejects and revokes the object URL', async () => {
  const browser = mockBrowserImage({ width: 0, height: 0, decodeFails: true })
  try {
    const image = new File(['bad bytes'], 'bill.png', { type: 'image/png' })
    await assert.rejects(prepareUploadFile(image), /Image decoding failed/)
    assert.deepEqual(browser.revoked, ['blob:test-image'])
  } finally {
    browser.restore()
  }
})
