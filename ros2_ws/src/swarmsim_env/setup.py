from setuptools import setup

package_name = 'swarmsim_env'

setup(
    name=package_name,
    version='0.1.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='swarmsim',
    maintainer_email='swarmsim@example.com',
    description='weather, failures, battery, sensor degradation, comms relay, scenarios',
    license='BSD-3-Clause',
    entry_points={
        'console_scripts': [
            'env_manager = swarmsim_env.env_manager:main',
            'sensor_fx = swarmsim_env.sensor_fx:main',
            'comms_relay = swarmsim_env.comms_relay:main',
            'battery_model = swarmsim_env.battery_model:main',
            'scenario = swarmsim_env.scenario:main',
            'flight_log = swarmsim_env.flight_log:main',
            'comms_probe = swarmsim_env.comms_probe:main',
            'inject = swarmsim_env.inject_cli:main',
            'isolation_check = swarmsim_env.isolation_check:main',
            'failure_matrix = swarmsim_env.failure_matrix:main',
        ],
    },
)
