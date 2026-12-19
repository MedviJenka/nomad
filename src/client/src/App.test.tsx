import { render, screen } from '@testing-library/react';
import App from './App';

// mapbox-gl needs WebGL, which jsdom doesn't have.
jest.mock('./components/MapView', () => () => <div data-testid="map" />);

test('renders the dashboard with telemetry and map', () => {
  render(<App />);
  expect(screen.getByRole('heading', { name: /drone dashboard/i })).toBeInTheDocument();
  expect(screen.getByTestId('map')).toBeInTheDocument();
  expect(screen.getByText(/simulated feed/i)).toBeInTheDocument();
});
