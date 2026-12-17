FROM osrf/ros:jazzy-desktop AS base

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.17 /uv /uvx /usr/local/bin/


FROM base AS sim

ARG PX4_MSGS_BRANCH=release/1.17
WORKDIR /root/ws

RUN git clone --depth 1 -b "${PX4_MSGS_BRANCH}" https://github.com/PX4/px4_msgs.git src/px4_msgs \
    && source /opt/ros/jazzy/setup.bash && colcon build --event-handlers console_direct-

RUN echo "source /root/ws/install/setup.bash" >> /root/.bashrc

# Python env: ROS's own Python 3.12 + system site-packages, so rclpy, px4_msgs
# and their apt-installed deps import alongside the uv-managed packages.
# Lives outside /project so the bind mount never hides it.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=/usr/bin/python3.12 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:$PATH

WORKDIR /project
COPY pyproject.toml uv.lock ./
RUN uv venv --system-site-packages /opt/venv \
    && uv sync --frozen --no-install-project

CMD ["bash"]


# PX4 SITL + Gazebo Harmonic + Micro XRCE-DDS Agent, on top of `sim`.
# Heavy (several GB, long first build), so it is a separate target.
FROM sim AS px4

ARG PX4_VERSION=v1.17.0
ARG XRCE_AGENT_VERSION=v2.4.3
ARG SYSTEM_PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends sudo lsb-release wget dmidecode \
    && rm -rf /var/lib/apt/lists/*

# PX4's setup script pip-installs into the system Python, so run it (and the
# build) with the plain system PATH instead of the uv venv.
# pip must not touch Debian's packages: install its own copies alongside
# (PIP_IGNORE_INSTALLED) and keep numpy at the version ROS is built against.
RUN git clone --depth 1 --branch "${PX4_VERSION}" --recursive --shallow-submodules \
        https://github.com/PX4/PX4-Autopilot.git /opt/PX4-Autopilot \
    && echo "numpy==$(/usr/bin/python3 -c 'import numpy; print(numpy.__version__)')" > /tmp/pip-constraints.txt \
    && PATH="${SYSTEM_PATH}" PIP_CONSTRAINT=/tmp/pip-constraints.txt PIP_IGNORE_INSTALLED=1 \
        bash /opt/PX4-Autopilot/Tools/setup/ubuntu.sh --no-nuttx \
    && rm -rf /var/lib/apt/lists/* /tmp/pip-constraints.txt

RUN cd /opt/PX4-Autopilot && PATH="${SYSTEM_PATH}" make px4_sitl

RUN git clone --depth 1 --branch "${XRCE_AGENT_VERSION}" \
        https://github.com/eProsima/Micro-XRCE-DDS-Agent.git /tmp/xrce-agent \
    && PATH="${SYSTEM_PATH}" cmake -S /tmp/xrce-agent -B /tmp/xrce-agent/build \
    && PATH="${SYSTEM_PATH}" cmake --build /tmp/xrce-agent/build -j"$(nproc)" \
    && cmake --install /tmp/xrce-agent/build \
    && ldconfig \
    && rm -rf /tmp/xrce-agent

WORKDIR /project
CMD ["bash"]
