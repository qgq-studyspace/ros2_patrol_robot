#!/usr/bin/env python3
"""Generate a Gazebo-compatible SDF from xacro URDF, with sensors embedded in links."""
import subprocess, sys, os, re

def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <xacro_file> [output_sdf]", file=sys.stderr)
        sys.exit(1)

    xacro_file = sys.argv[1]
    output_sdf = sys.argv[2] if len(sys.argv) > 2 else None

    # Step 1: Run xacro to get URDF string
    result = subprocess.run(
        ['ros2', 'run', 'xacro', 'xacro', xacro_file],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        print(f"xacro failed: {result.stderr}", file=sys.stderr)
        sys.exit(1)

    urdf_text = result.stdout

    # Step 2: Write URDF and use gz sdf with correct version
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w', suffix='.urdf', delete=False) as uf:
        uf.write(urdf_text)
        urdf_path = uf.name

    # Try gz sdf without --force-version
    result = subprocess.run(
        ['gz', 'sdf', '-p', urdf_path],
        capture_output=True, text=True
    )
    if result.returncode != 0:
        # Try ign sdf
        result = subprocess.run(
            ['ign', 'sdf', '-p', urdf_path],
            capture_output=True, text=True
        )
    os.unlink(urdf_path)

    if result.returncode != 0:
        # gz/ign sdf not available, use sdformat library directly
        try:
            import sdformat as sdf
        except ImportError:
            print("Neither 'gz sdf' nor sdformat Python library available", file=sys.stderr)
            sys.exit(1)

        sdf_root = sdf.Root()
        sdf_root.LoadSdfString(urdf_text)
        sdf_text = sdf_root.Element().ToElement().ToString("")
    else:
        sdf_text = result.stdout

    # Step 3: Move sensors from model level into base_footprint link
    sdf_text = fix_sensors(sdf_text)

    if output_sdf:
        os.makedirs(os.path.dirname(output_sdf), exist_ok=True)
        with open(output_sdf, 'w') as f:
            f.write(sdf_text)
        print(f"Written to {output_sdf}")
    else:
        print(sdf_text)

def fix_sensors(sdf_text):
    """Move model-level sensors into the base_footprint link."""
    # Find the base_footprint link section
    link_pattern = re.compile(
        r'(<link\s+name=["\']base_footprint["\'][^>]*>.*?</link>)', re.DOTALL
    )
    link_match = link_pattern.search(sdf_text)
    if not link_match:
        print("Warning: Could not find base_footprint link in SDF", file=sys.stderr)
        return sdf_text

    link_block = link_match.group(1)

    # Find all model-level <sensor>...</sensor> blocks (not inside <link>)
    sensor_pattern = re.compile(r'<sensor\s[^>]*>.*?</sensor>', re.DOTALL)
    sensors_found = []
    for m in sensor_pattern.finditer(sdf_text):
        before = sdf_text[:m.start()]
        link_opens = len(re.findall(r'<link\s', before))
        link_closes = len(re.findall(r'</link>', before))
        if link_opens <= link_closes:
            sensors_found.append(m.group(0))

    if not sensors_found:
        print("Warning: No model-level sensors found in SDF", file=sys.stderr)
        return sdf_text

    # Remove sensors from model level
    for sensor in sensors_found:
        sdf_text = sdf_text.replace(sensor, '', 1)

    # Insert into base_footprint link before </link>
    link_end = '</link>'
    indent = '      '
    sensors_str = ('\n' + indent).join(s.strip() for s in sensors_found)
    new_link = link_block.replace(link_end, f'\n{indent}{sensors_str}\n    {link_end}')
    sdf_text = sdf_text.replace(link_block, new_link, 1)

    return sdf_text

if __name__ == '__main__':
    main()
