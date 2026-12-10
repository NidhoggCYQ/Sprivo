import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { HubPage } from './pages/HubPage';
import { LibraryPage } from './pages/LibraryPage';
import { ReviewPage } from './pages/ReviewPage';
import { StoryboardPage } from './pages/StoryboardPage';

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Navigate to="/review" replace />} />
          <Route path="/review" element={<ReviewPage />} />
          <Route path="/review/:videoId" element={<ReviewPage />} />
          <Route path="/library" element={<LibraryPage />} />
          <Route path="/storyboard" element={<StoryboardPage />} />
          <Route path="/storyboard/:storyboardId" element={<StoryboardPage />} />
          <Route path="/hub" element={<HubPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
