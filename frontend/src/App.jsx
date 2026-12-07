import { useEffect, useState } from 'react'
import { Routes, Route } from 'react-router-dom'
import UploadPage from './pages/UploadPage.jsx'
import ResultsPage from './pages/ResultsPage.jsx'
import ReviewPage from './pages/ReviewPage.jsx'
import AppShell from './components/AppShell.jsx'
import { Toaster } from './components/ui/sonner.jsx'

function App() {
  // Full API response from POST /upload, lifted here so both routes can
  // read/write it without prop-drilling through a separate context provider.
  const [billData, setBillData] = useState(null)
  const [reviewData, setReviewData] = useState(null)
  const [reviewedPayload, setReviewedPayload] = useState(null)
  const [sourceFile, setSourceFile] = useState(null)
  const [language, setLanguage] = useState('en')

  useEffect(() => {
    document.documentElement.lang = language === 'bm' ? 'ms' : 'en'
  }, [language])

  return (
    <AppShell language={language} setLanguage={setLanguage} hasReview={Boolean(reviewData && sourceFile)} hasResults={Boolean(billData)}>
      <Routes>
        <Route path="/" element={<UploadPage language={language} setReviewData={setReviewData} setSourceFile={setSourceFile} setBillData={setBillData} />} />
        <Route path="/review" element={<ReviewPage language={language} reviewData={reviewData} sourceFile={sourceFile} setSourceFile={setSourceFile} setBillData={setBillData} setReviewedPayload={setReviewedPayload} />} />
        <Route
          path="/results"
          element={<ResultsPage language={language} billData={billData} setBillData={setBillData} reviewedPayload={reviewedPayload} setReviewedPayload={setReviewedPayload} setReviewData={setReviewData} setSourceFile={setSourceFile} />}
        />
      </Routes>
      <Toaster position="top-right" />
    </AppShell>
  )
}

export default App
