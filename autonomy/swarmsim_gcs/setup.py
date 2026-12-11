from setuptools import setup

package_name = 'swarmsim_gcs'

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
    description='ground station side of the reference autonomy: map merge, coverage, live preview',
    license='BSD-3-Clause',
    entry_points={'console_scripts': ['ground_station = swarmsim_gcs.ground_station:main']},
)
