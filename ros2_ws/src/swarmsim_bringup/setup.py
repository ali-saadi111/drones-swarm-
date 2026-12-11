from setuptools import setup

package_name = 'swarmsim_bringup'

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
    description='swarmsim bring-up and flight acceptance tests',
    license='BSD-3-Clause',
    entry_points={
        'console_scripts': [
            'hover_test = swarmsim_bringup.hover_test:main',
            'sensor_rates = swarmsim_bringup.sensor_rates:main',
            'sensor_check = swarmsim_bringup.sensor_check:main',
            'dashboard_feed = swarmsim_bringup.dashboard_feed:main',
            'survey_check = swarmsim_bringup.survey_check:main',
            'replay = swarmsim_bringup.replay:main',
            'sim_control = swarmsim_bringup.sim_control:main',
        ],
    },
)
