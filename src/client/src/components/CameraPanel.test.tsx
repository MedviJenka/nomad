import { render, screen } from '@testing-library/react';
import CameraPanel from './CameraPanel';
import type { VisionFeed } from '../hooks/useVision';
import type { Detection, VisionEvent, VisionState } from '../types/vision';

const box = { x: 0.1, y: 0.1, w: 0.2, h: 0.2 };
const det = (label: string): Detection => ({ label, score: 0.8, box });

function feed(state: Partial<VisionState> | null, events: VisionEvent[] = []): VisionFeed {
  return {
    state: state && { t: 1, cameraOnline: true, detectorReady: true, fps: 9.6, detections: [], lastEventId: null, ...state },
    events,
    connection: 'open',
  };
}

test('explains that the camera needs the live bridge', () => {
  render(<CameraPanel vision={{ state: null, events: [], connection: 'closed' }} live={false} />);
  expect(screen.getByText(/needs the live bridge/)).toBeInTheDocument();
  expect(screen.queryByRole('img')).not.toBeInTheDocument();
});

test('tells how to start a camera when no frames arrive', () => {
  render(<CameraPanel vision={feed({ cameraOnline: false })} live />);
  expect(screen.getByText(/just start patrol/)).toBeInTheDocument();
});

test('shows the stream and what is in view', () => {
  render(<CameraPanel vision={feed({ detections: [det('person'), det('person'), det('bus')] })} live />);
  expect(screen.getByAltText(/Drone camera/)).toHaveAttribute('src', expect.stringContaining('/camera/stream'));
  expect(screen.getByText('In view: 2 persons · 1 bus')).toBeInTheDocument();
  expect(screen.getByText(/Live · 10 fps/)).toBeInTheDocument();
  expect(screen.getByText('AI on')).toBeInTheDocument();
});

test('lists alerts with snapshot and altitude in m / ft', () => {
  const alert: VisionEvent = {
    id: 3, t: Date.UTC(2026, 0, 1, 12), label: 'person', score: 0.87, count: 2,
    position: { lat: 47.39812, lon: 8.54601 }, altM: 18.2,
  };
  render(<CameraPanel vision={feed({ lastEventId: 3 }, [alert])} live />);
  expect(screen.getByText('Person ×2')).toBeInTheDocument();
  expect(screen.getByText('87%')).toBeInTheDocument();
  expect(screen.getByText(/18\.2 m \/ 60 ft/)).toBeInTheDocument();
  expect(screen.getByAltText('person snapshot')).toHaveAttribute('src', expect.stringContaining('/vision/events/3/snapshot'));
});
