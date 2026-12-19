import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import RoutePanel from './RoutePanel';
import * as api from '../api/mission';
import type { Telemetry } from '../types/telemetry';
import type { Waypoint } from '../types/mission';

jest.mock('../api/mission');
const mocked = api as jest.Mocked<typeof api>;

const STATUS = { plan: null, progress: null, linked: true };
const ROUTE: Waypoint[] = [
  { lat: 47.3983, lon: 8.5456, altM: 30 },
  { lat: 47.3983, lon: 8.5462, altM: 40 },
];

function telemetry(patch: Partial<Telemetry> = {}): Telemetry {
  return {
    t: 1, lat: 47.3977, lon: 8.5456, altM: 0, headingDeg: 0, groundSpeedMps: 0, verticalSpeedMps: 0,
    armed: false, mode: 'LOITER', batteryPct: 90, ...patch,
  };
}

function setup(props: Partial<React.ComponentProps<typeof RoutePanel>> = {}) {
  const handlers = { onRouteChange: jest.fn(), onPlanningChange: jest.fn(), onDefaultAltChange: jest.fn() };
  render(
    <RoutePanel
      route={ROUTE}
      planning={false}
      defaultAltM={30}
      latest={telemetry()}
      live
      {...handlers}
      {...props}
    />,
  );
  return handlers;
}

const button = (name: RegExp) => screen.getByRole('button', { name });

beforeEach(() => {
  jest.resetAllMocks();
  Object.values(mocked).forEach((fn) => typeof fn === 'function' && (fn as jest.Mock).mockResolvedValue(STATUS));
});

test('empty route explains how to plan', () => {
  setup({ route: [] });
  expect(screen.getByText(/click the map to add waypoints/i)).toBeInTheDocument();
  expect(button(/fly route/i)).toBeDisabled();
});

test('simulated feed can draw but not fly', () => {
  setup({ live: false });
  expect(screen.getAllByRole('listitem')).toHaveLength(2);
  expect(button(/fly route/i)).toBeDisabled();
  expect(screen.getByText(/connect the live feed/i)).toBeInTheDocument();
});

test('shows altitude in metres and feet, and edits it', () => {
  const { onRouteChange } = setup();
  expect(screen.getAllByText('/ 98 ft')).toHaveLength(2); // waypoint 1 + the default altitude
  expect(screen.getByText('/ 131 ft')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText(/waypoint 2 altitude/i), { target: { value: '55' } });
  expect(onRouteChange).toHaveBeenCalledWith([ROUTE[0], { ...ROUTE[1], altM: 55 }]);
});

test('out-of-range altitude blocks flying', () => {
  setup({ route: [{ ...ROUTE[0], altM: 500 }] });
  expect(screen.getByLabelText(/waypoint 1 altitude/i)).toHaveAttribute('aria-invalid', 'true');
  expect(button(/fly route/i)).toBeDisabled();
});

test('reorders and removes waypoints', () => {
  const { onRouteChange } = setup();
  fireEvent.click(button(/move waypoint 2 up/i));
  expect(onRouteChange).toHaveBeenLastCalledWith([ROUTE[1], ROUTE[0]]);
  fireEvent.click(button(/remove waypoint 1/i));
  expect(onRouteChange).toHaveBeenLastCalledWith([ROUTE[1]]);
});

test('fly route uploads the plan, then starts it', async () => {
  const { onPlanningChange } = setup({ planning: true });
  fireEvent.change(screen.getByLabelText(/cruise speed/i), { target: { value: '6' } });
  fireEvent.click(button(/fly route/i));
  await waitFor(() => expect(mocked.startMission).toHaveBeenCalled());
  expect(mocked.uploadMission).toHaveBeenCalledWith({ waypoints: ROUTE, speedMps: 6, returnHome: true });
  expect(onPlanningChange).toHaveBeenCalledWith(false);
});

test('home is disabled on the ground', () => {
  setup();
  expect(button(/^home$/i)).toBeDisabled();
});

test('in flight: pause and home are available, errors are shown', async () => {
  mocked.goHome.mockRejectedValue(new Error('PX4 refused: COMMAND_DENIED'));
  setup({ latest: telemetry({ armed: true, mode: 'MISSION', mission: { current: 1, total: 2 } }) });
  expect(screen.getByText(/waypoint 2 \/ 2/i)).toBeInTheDocument();
  expect(button(/resume/i)).toBeDisabled();
  fireEvent.click(button(/pause/i));
  await waitFor(() => expect(mocked.pauseMission).toHaveBeenCalled());
  await waitFor(() => expect(button(/^home$/i)).toBeEnabled()); // buttons lock while a command runs
  fireEvent.click(button(/^home$/i));
  expect(await screen.findByRole('alert')).toHaveTextContent('PX4 refused: COMMAND_DENIED');
});

test('landed mid-route says where it stopped', () => {
  setup({ latest: telemetry({ armed: false, mission: { current: 1, total: 2 } }) });
  expect(screen.getByText(/stopped at waypoint 2 \/ 2/i)).toBeInTheDocument();
  expect(screen.getAllByRole('listitem')[1]).not.toHaveClass('wp-current');
});

test('paused mid-route can resume', () => {
  setup({ latest: telemetry({ armed: true, mode: 'LOITER', mission: { current: 0, total: 2 } }) });
  expect(button(/resume/i)).toBeEnabled();
  expect(button(/pause/i)).toBeDisabled();
});
